"""
Financial Pydantic Schemas — FASE 8

Frontend CANNOT send: remaining_amount, paid_amount, cash_balance, balance_after.
Backend calculates all derived values.
"""

from datetime import datetime
from typing import Optional, List
from pydantic import BaseModel, ConfigDict, Field

from app.presentation.schemas.money import Money, NonNegativeMoney, PositiveMoney


# ── Payment ──────────────────────────────────────────


class PaymentCreate(BaseModel):
    """Payment creation schema.

    Note: order_codigo is taken from the URL path parameter,
    not required in the body.
    """

    amount: PositiveMoney = Field(..., description="Payment amount > 0")
    method: str = Field("CASH", description="CASH, PIX, CARD, TRANSFER, OTHER")
    reference: Optional[str] = None
    idempotency_key: Optional[str] = None
    notes: Optional[str] = None


class PaymentResponse(BaseModel):
    id: int
    order_codigo: str
    amount: Money
    method: str
    status: str
    paid_at: Optional[datetime] = None
    reference: Optional[str] = None
    idempotency_key: Optional[str] = None
    notes: Optional[str] = None
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


# ── Receivable ───────────────────────────────────────


class ReceivableResponse(BaseModel):
    id: int
    customer_codigo: str
    order_codigo: str
    original_amount: Money
    paid_amount: Money
    remaining_amount: Money = Field(description="Derived: original - paid")
    due_date: Optional[datetime] = None
    status: str
    created_at: datetime
    settled_at: Optional[datetime] = None

    model_config = ConfigDict(from_attributes=True)


# ── Expense ──────────────────────────────────────────


class ExpenseCreate(BaseModel):
    description: str = Field(..., min_length=1)
    amount: PositiveMoney = Field(..., description="Expense amount > 0")
    category: str = Field("OTHER")
    date: Optional[datetime] = None
    payment_method: Optional[str] = None
    notes: Optional[str] = None
class ExpenseResponse(BaseModel):
    id: int
    description: str
    amount: Money
    category: str
    date: datetime
    payment_method: Optional[str] = None
    notes: Optional[str] = None
    status: str
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class ExpenseEdit(BaseModel):
    """Schema for editing an existing expense.

    Only fields provided are updated; others remain unchanged.
    """
    description: Optional[str] = None
    amount: Optional[PositiveMoney] = Field(None, description="Expense amount must be > 0")
    category: Optional[str] = Field(None, description="ExpenseCategory value (e.g. FUEL, MAINTENANCE, SUPPLIES, UTILITIES, SALARY, TAX, OTHER)")
    notes: Optional[str] = None

    model_config = ConfigDict(from_attributes=True)

# ── Cash Movement ────────────────────────────────────



class CashMovementResponse(BaseModel):
    id: int
    type: str
    amount: Money
    description: str
    reference_type: Optional[str] = None
    reference_id: Optional[str] = None
    balance_after: Money
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


# ── Cash Session (gaveta) — FASE 9 ───────────────────


class CashSessionResponse(BaseModel):
    id: int
    status: str
    opening_balance: Money
    expected_balance: Optional[Money] = None
    counted_balance: Optional[Money] = None
    difference: Optional[Money] = None
    opened_at: datetime
    closed_at: Optional[datetime] = None
    opened_by: Optional[str] = None
    closed_by: Optional[str] = None
    opening_notes: Optional[str] = None
    closing_notes: Optional[str] = None

    model_config = ConfigDict(from_attributes=True)


class CashSessionOpenRequest(BaseModel):
    opening_balance: NonNegativeMoney = Field(..., description="Fundo de abertura (>= 0)")
    opening_notes: Optional[str] = None


class CashSessionCloseRequest(BaseModel):
    counted_balance: NonNegativeMoney = Field(..., description="Valor contado na gaveta (conferência cega, >= 0)")
    notes: Optional[str] = None


class CashSessionOpenResponse(BaseModel):
    status: str
    session: CashSessionResponse
    opening_balance: Money


class CashSessionCloseResponse(BaseModel):
    status: str
    session: CashSessionResponse
    expected_balance: Money = Field(description="Saldo esperado pelo livro caixa no fechamento")
    counted_balance: Money = Field(description="Valor contado pelo operador")
    difference: Money = Field(description="counted_balance - expected_balance")
    book_balance: Money = Field(description="Saldo bruto do livro caixa antes da conferência")


class CashSessionListResponse(BaseModel):
    items: List[CashSessionResponse]
    total: int
    page: int
    page_size: int
    total_pages: int


# ── Financial Reports ────────────────────────────────


class DailySummaryResponse(BaseModel):
    date: str
    total_receipts: Money
    total_expenses: Money
    net_result: Money


class PeriodDayResponse(BaseModel):
    date: str
    receipts: Money
    expenses: Money
    net_result: Money


class PeriodTotalsResponse(BaseModel):
    from_date: str = Field(alias="from")
    to_date: str = Field(alias="to")
    total_receipts: Money
    total_expenses: Money
    net_result: Money

    model_config = ConfigDict(populate_by_name=True)


class PeriodComparisonResponse(BaseModel):
    # None quando o período anterior está zerado (a tela mostra "—")
    receipts_pct: Optional[float] = None
    expenses_pct: Optional[float] = None
    net_pct: Optional[float] = None


class PeriodSummaryResponse(BaseModel):
    from_date: str = Field(alias="from")
    to_date: str = Field(alias="to")
    days: int
    total_receipts: Money
    total_expenses: Money
    net_result: Money
    daily: list[PeriodDayResponse]
    previous: PeriodTotalsResponse
    comparison: PeriodComparisonResponse

    model_config = ConfigDict(populate_by_name=True)


class CategoryBreakdownItem(BaseModel):
    category: str
    total: Money
    pct: Optional[float] = Field(None, description="% do total do período (None quando total = 0)")


class CategoryBreakdownResponse(BaseModel):
    from_date: str = Field(alias="from")
    to_date: str = Field(alias="to")
    days: int
    total: Money
    items: List[CategoryBreakdownItem]

    model_config = ConfigDict(populate_by_name=True)


class MethodBreakdownItem(BaseModel):
    method: str
    total: Money
    pct: Optional[float] = Field(None, description="% do total do período (None quando total = 0)")


class MethodBreakdownResponse(BaseModel):
    from_date: str = Field(alias="from")
    to_date: str = Field(alias="to")
    days: int
    total: Money
    items: List[MethodBreakdownItem]

    model_config = ConfigDict(populate_by_name=True)


class AgingBucketResponse(BaseModel):
    bucket: str = Field(description="0-30 | 31-60 | 61-90 | 90+ (dias de atraso; não vencidos contam como 0)")
    count: int
    total: Money = Field(description="Soma de remaining_amount no bucket")


class ReceivablesSummaryResponse(BaseModel):
    generated_at: datetime
    open_count: int
    open_total: Money = Field(description="Soma de remaining_amount em aberto")
    overdue_count: int
    overdue_total: Money
    buckets: List[AgingBucketResponse]


# ── P2 — analytics (dre, products, projection, team, hourly, conciliation) ──


class DreExpenseItem(BaseModel):
    category: str
    total: Money
    pct: Optional[float] = Field(None, description="% da despesa total do período (None quando total = 0)")


class DreResponse(BaseModel):
    from_date: str = Field(alias="from")
    to_date: str = Field(alias="to")
    days: int
    revenue: Money = Field(description="Soma de subtotal dos itens vendidos no período")
    cmv: Money = Field(description="CMV ponderado só dos produtos com nota CONFIRMED")
    gross_profit: Money
    expenses: Money
    result: Money
    cmv_coverage: Optional[float] = Field(
        None, description="% da receita com custo conhecido (None quando receita = 0)"
    )
    expense_items: List[DreExpenseItem]

    model_config = ConfigDict(populate_by_name=True)


class ProductMarginItem(BaseModel):
    product_codigo: str
    product_nome: str
    quantity: int
    revenue: Money
    unit_cost: Optional[Money] = Field(None, description="Custo médio ponderado (None sem nota CONFIRMED)")
    cost_known: bool
    margin: Optional[Money] = Field(None, description="revenue − qty×unit_cost (None quando cost_known=false)")
    margin_pct: Optional[float]


class ProductsResponse(BaseModel):
    from_date: str = Field(alias="from")
    to_date: str = Field(alias="to")
    days: int
    revenue: Money
    items: List[ProductMarginItem]

    model_config = ConfigDict(populate_by_name=True)


class ProjectionDay(BaseModel):
    date: str
    inflow: Money
    outflow: Money
    balance: Money


class ProjectionResponse(BaseModel):
    generated_at: datetime
    horizon: int
    current_balance: Money
    expected_in: Money = Field(description="Recebíveis com vencimento até o fim do horizonte")
    avg_daily_expenses: Money
    expected_out: Money
    projected_balance: Money
    daily: List[ProjectionDay]
    model: str = Field(description="Rótulo honesto do modelo (sem ML)")


class TeamDriverItem(BaseModel):
    driver_id: str
    nome: Optional[str] = None
    assigned: int
    delivered: int
    failed: int
    avg_minutes: Optional[float] = None


class TeamResponse(BaseModel):
    days: int
    generated_at: datetime
    by_driver: List[TeamDriverItem]
    salary_total: Money
    note: str


class HourlyBucket(BaseModel):
    hour: int = Field(ge=0, le=23)
    count: int
    total: Money


class HourlyResponse(BaseModel):
    from_date: str = Field(alias="from")
    to_date: str = Field(alias="to")
    days: int
    buckets: List[HourlyBucket] = Field(description="24 buckets (00–23) por hora de paid_at")
    total: Money

    model_config = ConfigDict(populate_by_name=True)


class ConciliationItem(BaseModel):
    payment_id: int
    order_codigo: str
    amount: Money
    method: str
    status: str
    has_cash_movement: bool
    receivable_status: Optional[str] = None
    receivable_delta: Optional[Money] = Field(None, description="paid_amount − soma de pagamentos (0 = ok)")
    issues: List[str] = Field(
        description="Códigos 'a revisar': sem_movimento_de_caixa | sem_recebivel | recebivel_em_divergencia"
    )


class ConciliationResponse(BaseModel):
    from_date: str = Field(alias="from")
    to_date: str = Field(alias="to")
    days: int
    checked: int
    matched: int
    to_review: int
    items: List[ConciliationItem] = Field(description="Divergências (teto 200); matched não vem item a item")
    note: str

    model_config = ConfigDict(populate_by_name=True)


# ── Paginated responses ─────────────────────────────


class PaymentListResponse(BaseModel):
    items: List[PaymentResponse]
    total: int
    page: int
    page_size: int
    total_pages: int


class ReceivableListResponse(BaseModel):
    items: List[ReceivableResponse]
    total: int
    page: int
    page_size: int
    total_pages: int


class ExpenseListResponse(BaseModel):
    items: List[ExpenseResponse]
    total: int
    page: int
    page_size: int
    total_pages: int


class CashMovementListResponse(BaseModel):
    items: List[CashMovementResponse]
    total: int
    page: int
    page_size: int
    total_pages: int


# ── P3 — orçamento, relatórios salvos e auditoria ─────


class BudgetItem(BaseModel):
    category: str = Field(..., min_length=1, max_length=100)
    amount: NonNegativeMoney = Field(..., description="Meta do mês (>= 0)")


class BudgetUpsertRequest(BaseModel):
    """Substitui TODOS os itens do mês (replace-all por tenant+ano+mês)."""

    year: int = Field(..., ge=2020, le=2100)
    month: int = Field(..., ge=1, le=12)
    items: List[BudgetItem] = Field(..., max_length=50)


class BudgetResponse(BaseModel):
    year: int
    month: int
    items: List[BudgetItem]
    total: Money


class SavedReportCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=100)
    report_type: str = Field(..., min_length=1, max_length=50)
    params: Optional[dict] = None


class SavedReportResponse(BaseModel):
    id: int
    name: str
    report_type: str
    params: Optional[dict] = None
    created_by: Optional[str] = None
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class SavedReportListResponse(BaseModel):
    items: List[SavedReportResponse]
    total: int


class FinanceAuditItem(BaseModel):
    id: str
    actor_id: str
    action: str
    resource: str
    resource_id: str
    result: str
    timestamp: datetime
    before_json: Optional[dict] = None
    after_json: Optional[dict] = None
    details: Optional[dict] = None

    model_config = ConfigDict(from_attributes=True)


class FinanceAuditResponse(BaseModel):
    days: int
    total: int = Field(description="Itens retornados (limitado pelo parâmetro limit)")
    items: List[FinanceAuditItem]
