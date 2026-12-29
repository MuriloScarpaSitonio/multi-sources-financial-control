from decimal import ROUND_HALF_UP, Decimal, DecimalException

from django.core.validators import FileExtensionValidator
from django.utils import timezone

from rest_framework import serializers
from rest_framework.exceptions import NotFound

from shared.serializers_utils import CustomChoiceField

from . import choices
from .adapters.key_value_store import get_dollar_conversion_rate
from .domain import commands
from .domain.exceptions import ValidationError as DomainValidationError
from .domain.models import Asset as AssetDomainModel
from .domain.models import TransactionDTO
from .integrations.trades.schemas import TradeRate, TradeRates
from .models import (
    Asset,
    AssetMetaData,
    AssetReadModel,
    AssetsTotalInvestedSnapshot,
    PassiveIncome,
    Transaction,
)
from .service_layer import messagebus
from .service_layer.unit_of_work import DjangoUnitOfWork

# region: custom fields


# endregion: custom fields


class MinimalAssetSerializer(serializers.ModelSerializer):
    type = CustomChoiceField(choices=choices.AssetTypes.choices)
    code = serializers.CharField(max_length=100, required=False)

    class Meta:
        model = Asset
        fields = ("id", "code", "type", "currency", "description", "is_held_in_self_custody")


class TransactionSimulateSerializer(serializers.Serializer):
    price = serializers.DecimalField(decimal_places=8, max_digits=15)
    quantity = serializers.DecimalField(decimal_places=8, max_digits=15, required=False)
    total = serializers.DecimalField(decimal_places=8, max_digits=20, required=False)

    def validate(self, attrs):
        if attrs.get("quantity") is None and attrs.get("total") is None:
            raise serializers.ValidationError("`quantity` or `total` is required")
        return attrs


class TransactionSerializer(serializers.ModelSerializer):
    user = serializers.HiddenField(default=serializers.CurrentUserDefault())

    class Meta:
        model = Transaction
        fields = (
            "id",
            "action",
            "price",
            "irpf_price",
            "quantity",
            "operation_date",
            "user",
            "current_currency_conversion_rate",
        )
        extra_kwargs = {
            "operation_date": {"required": True},
            "current_currency_conversion_rate": {"allow_null": False, "min_value": 1},
            # irpf_price is derived from the submitted `price` (split server-side
            # for BONIFICACAO); clients only read it to display the declared value
            # on bonificação rows.
            "irpf_price": {"read_only": True},
        }


class TransactionListSerializer(TransactionSerializer):
    action = CustomChoiceField(choices=choices.TransactionActions.choices)
    asset = MinimalAssetSerializer(read_only=True)
    asset_pk = serializers.IntegerField(write_only=True, allow_null=False, required=False)

    class Meta(TransactionSerializer.Meta):
        fields = TransactionSerializer.Meta.fields + ("asset", "asset_pk")

    @staticmethod
    def _apply_bonificacao_price_split(validated_data: dict) -> None:
        # User submits a single `price`. For BONIFICACAO the submitted value is
        # the company-declared IRPF price; the real cost is zero. Split into the
        # two DB columns before constructing the DTO.
        if validated_data.get("action") == choices.TransactionActions.bonificacao:
            validated_data["irpf_price"] = validated_data["price"]
            validated_data["price"] = Decimal()

    def create(self, validated_data: dict) -> Transaction:
        try:
            asset: Asset = Asset.objects.annotate_for_domain().get(
                user=validated_data.pop("user"), pk=validated_data.pop("asset_pk")
            )
        except Asset.DoesNotExist as e:
            raise NotFound({"asset": "Not found."}) from e

        self._apply_bonificacao_price_split(validated_data)
        try:
            asset_domain = asset.to_domain()
            asset_domain.add_transaction(transaction_dto=TransactionDTO(**validated_data))
            uow = DjangoUnitOfWork(asset_pk=asset.pk)
            messagebus.handle(message=commands.CreateTransactions(asset=asset_domain), uow=uow)
            transaction = uow.assets.transactions.seen.pop()  # hacky for DRF
            transaction.asset = asset  # set to avoid doing a query to get `Asset` infos when
            # serializing `transaction` object
            return transaction
        except DomainValidationError as e:
            raise serializers.ValidationError(e.detail) from e

    def update(self, instance: Transaction, validated_data: dict) -> Transaction:
        try:
            validated_data.pop("user")
            validated_data.pop("asset_pk", None)
            self._apply_bonificacao_price_split(validated_data)

            is_held_in_self_custody = AssetMetaData.objects.filter(
                asset_id=self.instance.asset_id
            ).exists()
            asset_domain: AssetDomainModel = (
                Asset.objects.annotate_for_domain(is_held_in_self_custody)
                .get(id=instance.asset_id)
                .to_domain()
            )

            asset_domain.update_transaction(
                dto=TransactionDTO(**validated_data), transaction=instance
            )
            messagebus.handle(
                message=commands.UpdateTransaction(transaction=instance, asset=asset_domain),
                uow=DjangoUnitOfWork(asset_pk=instance.asset_id),
            )
            return instance
        except DomainValidationError as e:
            raise serializers.ValidationError(e.detail) from e

    def delete(self) -> None:
        is_held_in_self_custody = AssetMetaData.objects.filter(
            asset_id=self.instance.asset_id
        ).exists()
        asset_domain: AssetDomainModel = (
            Asset.objects.annotate_for_domain(is_held_in_self_custody)
            .get(id=self.instance.asset_id)
            .to_domain()
        )
        try:
            asset_domain.validate_delete_transaction_command(
                dto=TransactionDTO(
                    action=self.instance.action,
                    quantity=self.instance.quantity,
                    price=self.instance.price,
                    operation_date=self.instance.operation_date,
                )
            )
        except DomainValidationError as e:
            raise serializers.ValidationError(e.detail) from e

        messagebus.handle(
            message=commands.DeleteTransaction(transaction=self.instance, asset=asset_domain),
            uow=DjangoUnitOfWork(asset_pk=self.instance.asset_id),
        )


class ImportedTransactionSerializer(TransactionListSerializer):
    def validate(self, attrs):
        quote = self.context.get("quote")
        if quote is not None and quote.value is None:
            raise serializers.ValidationError(quote.source)
        return super().validate(attrs)


class PassiveIncomeSerializer(serializers.ModelSerializer):
    user = serializers.HiddenField(default=serializers.CurrentUserDefault())
    type = CustomChoiceField(choices=choices.PassiveIncomeTypes.choices)
    event_type = CustomChoiceField(choices=choices.PassiveIncomeEventTypes.choices)
    asset = MinimalAssetSerializer(read_only=True)
    asset_pk = serializers.IntegerField(write_only=True, allow_null=False, required=False)

    class Meta:
        model = PassiveIncome
        fields = (
            "id",
            "type",
            "event_type",
            "operation_date",
            "amount",
            "user",
            "asset",
            "asset_pk",
            "current_currency_conversion_rate",
        )
        extra_kwargs = {"current_currency_conversion_rate": {"allow_null": False, "min_value": 1}}

    def validate(self, attrs: dict) -> dict:
        asset_pk = self.instance.asset_id if self.instance is not None else attrs.get("asset_pk")
        current_currency_conversion_rate = attrs.get("current_currency_conversion_rate")
        if (
            current_currency_conversion_rate
            and attrs["event_type"] == choices.PassiveIncomeEventTypes.provisioned
        ):
            raise serializers.ValidationError(
                {
                    "current_currency_conversion_rate": (
                        "Esta propriedade precisa ser omitidata para eventos do tipo "
                        + choices.PassiveIncomeEventTypes.provisioned
                    )
                }
            )

        try:
            asset = Asset.objects.only("currency", "type").get(user=attrs.pop("user"), pk=asset_pk)
        except Asset.DoesNotExist as e:
            raise NotFound({"asset": "Not found."}) from e

        if (
            asset.type == choices.AssetTypes.fixed_br
            and attrs["type"] != choices.PassiveIncomeTypes.interest
        ):
            raise serializers.ValidationError(
                {"type": "Ativos de classe Renda fixa BR aceitam apenas rendimentos do tipo Juros"}
            )
        if (
            asset.type != choices.AssetTypes.fixed_br
            and attrs["type"] == choices.PassiveIncomeTypes.interest
        ):
            raise serializers.ValidationError(
                {"type": "Rendimentos do tipo Juros são exclusivos de ativos de Renda fixa BR"}
            )

        if asset.currency == choices.Currencies.real:
            attrs["current_currency_conversion_rate"] = 1

        if attrs["event_type"] == choices.PassiveIncomeEventTypes.credited:
            if attrs["operation_date"] > timezone.localdate():
                raise serializers.ValidationError(
                    {
                        "operation_date": (
                            "Rendimentos já creditados não podem ser criados no futuro"
                        )
                    }
                )
            if asset.currency != choices.Currencies.real and current_currency_conversion_rate in (
                None,
                1,
            ):
                raise serializers.ValidationError(
                    {
                        "current_currency_conversion_rate": (
                            "Esta propriedade não pode ser omitida ou ter valor igual a 1 se a "
                            f"moeda do ativo for diferente de {choices.Currencies.real}"
                        )
                    }
                )

            choice = choices.AssetTypes(asset.type)
            if not choice.accept_incomes and asset.type != choices.AssetTypes.fixed_br:
                raise serializers.ValidationError(
                    {"type": f"Ativos de classe {choice.label} não aceitam rendimentos"}
                )
        else:
            if asset.currency == choices.Currencies.dollar:
                attrs["current_currency_conversion_rate"] = get_dollar_conversion_rate()

        return attrs

    def create(self, validated_data: dict) -> PassiveIncome:
        validated_data.update(asset_id=validated_data.pop("asset_pk"))
        return super().create(validated_data=validated_data)

    def update(self, instance: PassiveIncome, validated_data: dict) -> PassiveIncome:
        return super().update(instance, validated_data)


class AssetSerializer(MinimalAssetSerializer):
    objective = CustomChoiceField(choices=choices.AssetObjectives.choices)
    liquidity_type = CustomChoiceField(
        choices=choices.LiquidityTypes.choices, required=False, allow_null=True
    )
    indexer = CustomChoiceField(
        choices=choices.FixedIncomeIndexers.choices, required=False, allow_null=True
    )
    user = serializers.HiddenField(default=serializers.CurrentUserDefault())
    code = serializers.CharField(max_length=100, required=False, allow_blank=True, default="")

    # é um ativo custodiado pelo banco emissor?
    # (ou seja, aplica-se apenas para renda fixa e  nao pode ser sincronizado pela b3)
    is_held_in_self_custody = serializers.BooleanField(
        default=False, required=False, write_only=True
    )

    class Meta:
        model = Asset
        fields = MinimalAssetSerializer.Meta.fields + (
            "id",
            "objective",
            "user",
            "description",
            "is_held_in_self_custody",
            "liquidity_type",
            "maturity_date",
            "indexer",
        )
        extra_kwargs = {"description": {"default": ""}}

    def validate_is_held_in_self_custody(self, value: bool) -> bool:
        if self.instance is not None and value:
            raise serializers.ValidationError(
                "Você não pode alterar esse campo. Se necessário, delete este ativo "
                "e adicione um novo"
            )
        return value

    def validate(self, attrs: dict) -> dict:
        is_held_in_self_custody = attrs.get("is_held_in_self_custody", False)
        code = attrs.get("code")

        if is_held_in_self_custody:
            if code:
                raise serializers.ValidationError(
                    {
                        "code": "Ativos custodiados fora da B3 não devem ter um código. "
                        "O código será gerado automaticamente a partir da descrição."
                    }
                )
            attrs.pop("code", None)
        else:
            if not code:
                raise serializers.ValidationError(
                    {"code": "Este campo é obrigatório para ativos custodiados na B3."}
                )

        # Validate liquidity fields for FIXED_BR assets
        if self.instance is None:
            asset_type = attrs.get("type")
            liquidity_type = attrs.get("liquidity_type")
            maturity_date = attrs.get("maturity_date")
            indexer = attrs.get("indexer")
        else:
            asset_type = attrs.get("type", self.instance.type)
            liquidity_type = attrs.get("liquidity_type", self.instance.liquidity_type)
            maturity_date = attrs.get("maturity_date", self.instance.maturity_date)
            indexer = attrs.get("indexer", self.instance.indexer)

        if asset_type == choices.AssetTypes.fixed_br:
            if not indexer:
                raise serializers.ValidationError(
                    {"indexer": "Este campo é obrigatório para ativos de renda fixa."}
                )
            if (
                indexer
                in (choices.FixedIncomeIndexers.ipca, choices.FixedIncomeIndexers.prefixed)
                and maturity_date is None
            ):
                raise serializers.ValidationError(
                    {
                        "maturity_date": (
                            "Este campo é obrigatório para ativos IPCA e prefixados."
                        )
                    }
                )
            # For new FIXED_BR assets, liquidity_type is required
            if self.instance is None and not liquidity_type:
                raise serializers.ValidationError(
                    {"liquidity_type": "Este campo é obrigatório para ativos de renda fixa."}
                )
            # For existing FIXED_BR assets with empty liquidity_type, force setting it on edit
            if (
                self.instance is not None
                and not self.instance.liquidity_type
                and not liquidity_type
            ):
                raise serializers.ValidationError(
                    {"liquidity_type": "Este campo é obrigatório para ativos de renda fixa."}
                )
            # maturity_date must be in the future when creating
            if (
                self.instance is None
                and maturity_date is not None
                and maturity_date <= timezone.localdate()
            ):
                raise serializers.ValidationError(
                    {"maturity_date": "A data de vencimento deve ser no futuro."}
                )
        else:
            # Clear liquidity fields for non-FIXED_BR assets
            attrs["liquidity_type"] = ""
            attrs["maturity_date"] = None
            attrs["indexer"] = ""

        return super().validate(attrs)

    def update(self, instance: Asset, validated_data: dict) -> Asset:
        try:
            validated_data.pop("user")
            uow = DjangoUnitOfWork(asset_pk=instance.pk)

            messagebus.handle(
                message=commands.UpdateAsset(
                    asset=AssetDomainModel(id=instance.pk, **validated_data), db_instance=instance
                ),
                uow=uow,
            )
            return uow.assets.seen.pop()  # hacky for DRF
        except DomainValidationError as e:
            raise serializers.ValidationError(e.detail) from e

    def create(self, validated_data: dict) -> Asset:
        try:
            uow = DjangoUnitOfWork(user_id=validated_data.pop("user").pk)
            messagebus.handle(
                message=commands.CreateAsset(asset=AssetDomainModel(**validated_data)), uow=uow
            )
            return uow.assets.seen.pop()  # hacky for DRF
        except DomainValidationError as e:
            raise serializers.ValidationError(e.detail) from e

    def get_unique_together_validators(self):
        return []  # this is being handled in the service layer


class AssetSimulateSerializer(serializers.ModelSerializer):
    roi = serializers.SerializerMethodField(read_only=True)
    roi_percentage = serializers.SerializerMethodField(read_only=True)
    normalized_total_invested = serializers.SerializerMethodField(read_only=True)
    adjusted_avg_price = serializers.SerializerMethodField(read_only=True)

    class Meta:
        model = Asset
        fields = (
            "code",
            "adjusted_avg_price",
            "roi",
            "roi_percentage",
            "normalized_total_invested",
        )

    def get_roi(self, obj: Asset) -> Decimal:
        current_price = (
            obj.current_price_metadata
            if obj.currency == choices.Currencies.real
            else obj.current_price_metadata * self.context["current_currency_conversion_rate"]
        )
        return (current_price * obj.quantity_balance) - (
            (obj.normalized_avg_price * obj.quantity_balance)
            - obj.normalized_credited_incomes
            - obj.normalized_total_sold
        )

    def get_roi_percentage(self, obj: Asset) -> Decimal:
        return (self.get_roi(obj) / obj.normalized_total_bought) * Decimal("100.00")

    def get_normalized_total_invested(self, obj: Asset) -> Decimal:
        return obj.normalized_avg_price * obj.quantity_balance

    def get_adjusted_avg_price(self, obj: Asset) -> Decimal:
        return (
            obj.normalized_total_bought
            - obj.normalized_total_sold
            - obj.normalized_credited_incomes
        ) / obj.quantity_balance / (
            self.context["current_currency_conversion_rate"]
            if obj.currency == choices.Currencies.dollar else 1
        )


class AssetTransactionSimulateEndpointSerializer(serializers.Serializer):
    old = AssetSimulateSerializer()
    new = AssetSimulateSerializer()


class AssetReadModelSerializer(serializers.ModelSerializer):
    type = CustomChoiceField(read_only=True, choices=choices.AssetTypes.choices)
    sector = CustomChoiceField(read_only=True, choices=choices.AssetSectors.choices)
    objective = CustomChoiceField(read_only=True, choices=choices.AssetObjectives.choices)
    liquidity_type = CustomChoiceField(
        read_only=True, choices=choices.LiquidityTypes.choices, default="", allow_blank=True
    )
    indexer = CustomChoiceField(
        read_only=True,
        choices=choices.FixedIncomeIndexers.choices,
        default="",
        allow_blank=True,
    )
    normalized_total_invested = serializers.DecimalField(decimal_places=4, max_digits=20)
    normalized_roi = serializers.DecimalField(decimal_places=4, max_digits=20)
    roi_percentage = serializers.DecimalField(decimal_places=3, max_digits=20)
    percentage_invested = serializers.SerializerMethodField(read_only=True)
    current_price = serializers.DecimalField(
        max_digits=13, decimal_places=6, read_only=True, source="metadata.current_price"
    )
    current_price_updated_at = serializers.DateTimeField(
        read_only=True, source="metadata.current_price_updated_at"
    )

    class Meta:
        model = AssetReadModel
        fields = (
            "write_model_pk",
            "code",
            "description",
            "type",
            "sector",
            "objective",
            "quantity_balance",
            "current_price",
            "current_price_updated_at",
            "adjusted_avg_price",
            "normalized_roi",
            "roi_percentage",
            "normalized_total_invested",
            "currency",
            "percentage_invested",
            "is_held_in_self_custody",
            "liquidity_type",
            "maturity_date",
            "indexer",
        )

    def get_percentage_invested(self, obj: AssetReadModel) -> Decimal:
        try:
            result = obj.normalized_total_invested / self.context["total_invested_agg"]
        except (DecimalException, KeyError):
            result = Decimal()
        return result * Decimal("100.0")


class AssetRoidIndicatorsSerializer(serializers.Serializer):
    total = serializers.DecimalField(
        max_digits=20, decimal_places=2, read_only=True, rounding=ROUND_HALF_UP
    )
    total_diff_percentage = serializers.DecimalField(
        max_digits=15, decimal_places=2, read_only=True, rounding=ROUND_HALF_UP
    )
    ROI_opened = serializers.DecimalField(
        max_digits=20, decimal_places=2, read_only=True, rounding=ROUND_HALF_UP
    )
    ROI_closed = serializers.DecimalField(
        max_digits=20, decimal_places=2, read_only=True, rounding=ROUND_HALF_UP
    )
    yield_on_cost = serializers.DecimalField(
        max_digits=10,
        decimal_places=2,
        read_only=True,
        rounding=ROUND_HALF_UP,
        required=False,
    )


class AssetGrowthSerializer(serializers.Serializer):
    current_total = serializers.DecimalField(
        max_digits=20, decimal_places=2, read_only=True, rounding=ROUND_HALF_UP
    )
    historical_total = serializers.DecimalField(
        max_digits=20,
        decimal_places=2,
        read_only=True,
        rounding=ROUND_HALF_UP,
        allow_null=True,
    )
    historical_date = serializers.DateField(read_only=True, allow_null=True)
    growth_percentage = serializers.DecimalField(
        max_digits=10,
        decimal_places=2,
        read_only=True,
        rounding=ROUND_HALF_UP,
        allow_null=True,
    )


class AvgSerializer(serializers.Serializer):
    avg = serializers.DecimalField(
        max_digits=20, decimal_places=2, read_only=True, rounding=ROUND_HALF_UP
    )


class PassiveIncomesIndicatorsSerializer(AvgSerializer):
    current_credited = serializers.DecimalField(
        max_digits=20, decimal_places=2, read_only=True, rounding=ROUND_HALF_UP
    )
    provisioned_future = serializers.DecimalField(
        max_digits=20, decimal_places=2, read_only=True, rounding=ROUND_HALF_UP
    )
    diff_percentage = serializers.DecimalField(
        max_digits=15, decimal_places=2, read_only=True, rounding=ROUND_HALF_UP
    )


class _TransactionHistoricSerializer(serializers.Serializer):
    month = serializers.DateField(format="%d/%m/%Y")
    total_bought = serializers.DecimalField(
        max_digits=20, decimal_places=2, read_only=True, rounding=ROUND_HALF_UP
    )
    total_sold = serializers.DecimalField(
        max_digits=20, decimal_places=2, read_only=True, rounding=ROUND_HALF_UP
    )
    diff = serializers.DecimalField(
        max_digits=20, decimal_places=2, read_only=True, rounding=ROUND_HALF_UP
    )


class TransactionHistoricSerializer(AvgSerializer):
    historic = _TransactionHistoricSerializer(many=True)


class _TransactionYearlyHistoricSerializer(serializers.Serializer):
    year = serializers.DateField(format="%d/%m/%Y")
    total_bought = serializers.DecimalField(
        max_digits=20, decimal_places=2, read_only=True, rounding=ROUND_HALF_UP
    )
    total_sold = serializers.DecimalField(
        max_digits=20, decimal_places=2, read_only=True, rounding=ROUND_HALF_UP
    )
    diff = serializers.DecimalField(
        max_digits=20, decimal_places=2, read_only=True, rounding=ROUND_HALF_UP
    )


class TransactionYearlyHistoricSerializer(AvgSerializer):
    historic = _TransactionYearlyHistoricSerializer(many=True)


class TotalSerializer(serializers.Serializer):
    total = serializers.DecimalField(max_digits=20, decimal_places=2, rounding=ROUND_HALF_UP)


class AssetTypeReportSerializer(TotalSerializer):
    type = CustomChoiceField(choices=choices.AssetTypes.choices)


class AssetTotalInvestedBySectorReportSerializer(TotalSerializer):
    sector = CustomChoiceField(choices=choices.AssetSectors.choices)


class AssetTotalInvestedByObjectiveReportSerializer(TotalSerializer):
    objective = CustomChoiceField(choices=choices.AssetObjectives.choices)


class _PassiveIncomeHistoricSerializer(serializers.Serializer):
    credited = serializers.DecimalField(max_digits=20, decimal_places=2, rounding=ROUND_HALF_UP)
    provisioned = serializers.DecimalField(max_digits=20, decimal_places=2, rounding=ROUND_HALF_UP)
    month = serializers.DateField(format="%d/%m/%Y")


class PassiveIncomeHistoricSerializer(AvgSerializer):
    historic = _PassiveIncomeHistoricSerializer(many=True)


class _PassiveIncomeYearlyHistoricSerializer(serializers.Serializer):
    credited = serializers.DecimalField(max_digits=20, decimal_places=2, rounding=ROUND_HALF_UP)
    provisioned = serializers.DecimalField(max_digits=20, decimal_places=2, rounding=ROUND_HALF_UP)
    year = serializers.DateField(format="%d/%m/%Y")


class PassiveIncomeYearlyHistoricSerializer(AvgSerializer):
    historic = _PassiveIncomeYearlyHistoricSerializer(many=True)


class PassiveIncomeAssetsAggregationSerializer(serializers.Serializer):
    code = serializers.CharField()
    credited = serializers.DecimalField(max_digits=20, decimal_places=2, rounding=ROUND_HALF_UP)
    provisioned = serializers.DecimalField(max_digits=20, decimal_places=2, rounding=ROUND_HALF_UP)


class AssetsTotalInvestedSnapshotSerializer(serializers.ModelSerializer):
    class Meta:
        model = AssetsTotalInvestedSnapshot
        fields = ("operation_date", "total")


class AssetMetadataWriteSerializer(serializers.Serializer):
    instance: Asset

    current_price = serializers.DecimalField(max_digits=13, decimal_places=6, write_only=True)

    class Meta:
        fields = ("current_price",)

    def validate(self, attrs):
        if not self.instance.is_held_in_self_custody:
            raise serializers.ValidationError(
                {
                    "is_held_in_self_custody": (
                        "Apenas ativos custodiados fora da b3 podem ter os "
                        "preços atualizados diretamente"
                    )
                }
            )
        return super().validate(attrs)


class TransactionsSumSerializer(serializers.Serializer):
    bought = serializers.DecimalField(max_digits=12, decimal_places=2, rounding=ROUND_HALF_UP)
    sold = serializers.DecimalField(max_digits=12, decimal_places=2, rounding=ROUND_HALF_UP)


class TransactionsAssetTypeReportSerializer(serializers.Serializer):
    total_bought = serializers.DecimalField(max_digits=20, decimal_places=2, rounding=ROUND_HALF_UP)
    asset_type = CustomChoiceField(choices=choices.AssetTypes.choices)


class PassiveIncomeAssetTypeAggregationSerializer(serializers.Serializer):
    total_credited = serializers.DecimalField(
        max_digits=20, decimal_places=2, rounding=ROUND_HALF_UP
    )
    asset_type = CustomChoiceField(choices=choices.AssetTypes.choices)


class AssetOperationPeriodSerializer(serializers.Serializer):
    started_at = serializers.DateField()
    closed_at = serializers.DateField(allow_null=True)
    roi = serializers.DecimalField(max_digits=20, decimal_places=4, allow_null=True)


B3_IMPORT_OPERATIONS = ("negociacoes", "renda_fixa", "tesouro", "proventos")
B3_MAX_UPLOAD_BYTES = 10 * 1024 * 1024  # 10 MB


class InterRateOverrideSerializer(serializers.Serializer):
    code = serializers.CharField(max_length=100)
    action = serializers.ChoiceField(
        choices=[choices.TransactionActions.buy, choices.TransactionActions.sell]
    )
    operation_date = serializers.DateField(input_formats=["iso-8601"])
    rate = serializers.DecimalField(max_digits=8, decimal_places=2, min_value=Decimal("1.01"))


class InterImportSerializer(serializers.Serializer):
    file = serializers.FileField()
    dry_run = serializers.BooleanField()
    rate_overrides = serializers.JSONField(required=False)

    def validate_rate_overrides(self, value) -> TradeRates:
        rows = InterRateOverrideSerializer(data=value, many=True)
        rows.is_valid(raise_exception=True)
        rates: TradeRates = {}
        for row in rows.validated_data:
            key = row["code"], row["operation_date"], row["action"]
            if key in rates:
                raise serializers.ValidationError(
                    "Informe uma única cotação por ativo, data e operação."
                )
            rates[key] = TradeRate(row["rate"], "Manual")
        return rates

    def to_internal_value(self, data):
        files = self.context["request"].FILES
        if set(files) != {"file"} or len(files.getlist("file")) != 1:
            raise serializers.ValidationError(
                {"operation": "Inter", "detail": "Envie um único PDF do Inter."}
            )
        # DRF otherwise treats a missing multipart checkbox as False (apply)
        # and silently takes the last of several conflicting values.
        if len(data.getlist("dry_run")) != 1:
            raise serializers.ValidationError({"dry_run": "Informe se é uma pré-visualização."})
        if len(data.getlist("rate_overrides")) > 1:
            raise serializers.ValidationError(
                {"rate_overrides": "Envie uma única lista de cotações."}
            )
        return super().to_internal_value(data)


class B3ImportSerializer(serializers.Serializer):
    operations = serializers.ListField(
        child=serializers.ChoiceField(choices=B3_IMPORT_OPERATIONS), allow_empty=False
    )
    dry_run = serializers.BooleanField()
    create_missing_assets = serializers.BooleanField(required=False, default=False)
    workbook_dt = serializers.DateTimeField(required=False, allow_null=True)
    negociacao = serializers.FileField(
        required=False,
        allow_null=True,
        validators=[FileExtensionValidator(allowed_extensions=["xlsx"])],
    )
    posicao = serializers.FileField(
        required=False,
        allow_null=True,
        validators=[FileExtensionValidator(allowed_extensions=["xlsx"])],
    )
    movimentacao = serializers.FileField(
        required=False,
        allow_null=True,
        validators=[FileExtensionValidator(allowed_extensions=["xlsx"])],
    )
    proventos = serializers.FileField(
        required=False,
        allow_null=True,
        validators=[FileExtensionValidator(allowed_extensions=["xlsx"])],
    )

    def validate(self, attrs: dict) -> dict:
        # Normalize duplicates so an operation isn't executed (and its report
        # overwritten) more than once.
        attrs["operations"] = list(dict.fromkeys(attrs["operations"]))
        ops = set(attrs["operations"])
        negociacao = attrs.get("negociacao")
        posicao = attrs.get("posicao")
        movimentacao = attrs.get("movimentacao")
        proventos = attrs.get("proventos")

        for field_name, file in (
            ("negociacao", negociacao),
            ("posicao", posicao),
            ("movimentacao", movimentacao),
            ("proventos", proventos),
        ):
            # Extension is validated by FileExtensionValidator on the field; content is
            # validated by openpyxl downstream. Here we only cap the size before reading.
            if file is not None and file.size > B3_MAX_UPLOAD_BYTES:
                raise serializers.ValidationError({field_name: "Arquivo muito grande (máx. 10 MB)"})

        errors: dict = {}
        if "negociacoes" in ops and negociacao is None:
            errors["negociacao"] = "Necessário para importar negociações"
        if "proventos" in ops and proventos is None:
            errors["proventos"] = "Necessário para importar proventos"
        if attrs.get("create_missing_assets") and posicao is None:
            errors["posicao"] = "Necessário para criar ativos ausentes"
        if ops & {"renda_fixa", "tesouro"}:
            if posicao is None:
                errors["posicao"] = "Necessário para Renda Fixa / Tesouro"
            if movimentacao is None:
                errors["movimentacao"] = "Necessário para Renda Fixa / Tesouro"
            if attrs.get("workbook_dt") is None:
                errors["workbook_dt"] = "Necessário para Renda Fixa / Tesouro"
        if errors:
            raise serializers.ValidationError(errors)
        return attrs


class AssetImportResultSerializer(serializers.Serializer):
    dry_run = serializers.BooleanField()
    # reports maps each requested operation -> that handler's report dict
    # (heterogeneous, already JSON-serializable); passed through as-is.
    reports = serializers.DictField()


class FireAllocationAssetSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    code = serializers.CharField()
    description = serializers.CharField(allow_blank=True)
    total = serializers.DecimalField(max_digits=20, decimal_places=2)


class FireAllocationBucketSerializer(serializers.Serializer):
    assets = FireAllocationAssetSerializer(many=True)
    category = serializers.CharField()
    series = serializers.CharField(allow_null=True)
    total = serializers.DecimalField(max_digits=20, decimal_places=2)


class FireAllocationResponseSerializer(serializers.Serializer):
    as_of = serializers.DateField()
    buckets = FireAllocationBucketSerializer(many=True)
