"""V400 source contracts; browser regression is still required before release."""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
APP = (ROOT / "static/app.js").read_text(encoding="utf-8")
CSS = (ROOT / "static/v370-preserve-dashboard.css").read_text(encoding="utf-8")

def section(start, end):
    a = APP.index(start)
    return APP[a:APP.index(end, a)]

def test_kit_comparison_uses_sale_price_not_cost():
    card = section("function sv399QuoteKitCard(", "function sv399QuoteKitDetails(")
    assert "Preço de venda do projeto" in card
    assert "BRL(k.price)" not in card
    assert "Custo do kit" not in card
    suggest = section("async function ftSuggest(", "document.addEventListener('change'")
    assert "sv433BatchKitPrices(items,services,roofType)" in suggest
    pricing = section("async function sv433BatchKitPrices(", "async function ftSuggest(")
    assert "/api/v17/price-preview/batch" in pricing
    assert "salePrice:Number.isFinite(prices[k.id])?prices[k.id]:null" in pricing

def test_photo_fallback_hidden_when_image_exists():
    assert "data-sv400-photo-fallback" in APP
    assert ":has(img[data-ft-kit-photo])>[data-sv400-photo-fallback]" in CSS

def test_finance_available_in_new_proposals():
    assert "['finance','Financiamento']" in APP
    assert "Financiamento (proposta anterior)" not in APP
    assert "function sv400PaymentSync(f)" in APP

def test_account_and_selected_kit_controls():
    assert "data-sv-account-action=\"settings\"" in APP
    assert "v19Allowed('settings')" in APP
    assert "out.insertAdjacentHTML('beforeend','<section class=\"ft-quote-focus\">" in APP
    assert "data-sv400-client-summary" in APP
