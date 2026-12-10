"""Focused layout regression checks for v379; the full browser suite also runs in CI."""
from pathlib import Path
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
CSS = ROOT / "static" / "v370-preserve-dashboard.css"

def test_lead_overview_and_company_logo_layout():
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={"width": 1400, "height": 900})
        page.set_content("""<html data-company-brand="true"><body style="--accent:#7050a5;--accent-rgb:112,80,165;--accent-soft:#eee;--sv-panel:white;--sv-border:#ddd">
        <div class="layout" data-page="leads" data-texture="none">
        <aside class="side" style="width:284px"><div class="side-top"><div class="brand company-workspace-brand">
        <div class="workspace-logo"><img class="sv-workspace-logo-img" src="data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='800' height='100'%3E%3Crect width='800' height='100' fill='black'/%3E%3C/svg%3E"></div>
        <div class="company-workspace-label"><strong>Empresa de teste com nome muito longo</strong><small>CRM · SOLARVIEWER</small></div>
        </div></div></aside>
        <main style="width:100%"><section class="module-summary-leads"><div class="module-summary-grid">
        <article class="module-stat">Total</article><article class="module-stat">Ativos</article><article class="module-stat">Agendados</article><article class="module-stat">Arquivados</article><article class="module-stat">Convertidos</article>
        </div></section><div class="sv-lead-command"><div class="module-toolbar">Busca</div><a class="btn">Agendamentos</a><button class="sv-map-launch"><span class="sv-map-art"></span><span>Mapa comercial</span></button></div></main></div>
        </body></html>""")
        page.add_style_tag(content=(ROOT / "static" / "v23.css").read_text(encoding="utf-8"))
        page.add_style_tag(content=CSS.read_text(encoding="utf-8"))
        page.wait_for_function("document.querySelector('img').complete")
        grid = page.locator(".module-summary-grid")
        assert len(grid.evaluate("(e) => getComputedStyle(e).gridTemplateColumns.split(' ')")) == 5
        cards = page.locator(".module-stat")
        assert cards.first.bounding_box()["y"] == cards.last.bounding_box()["y"]
        command = page.locator(".sv-lead-command").bounding_box()
        banner = page.locator(".sv-map-launch").bounding_box()
        assert abs(command["width"] - banner["width"]) < 2
        logo = page.locator(".sv-workspace-logo-img").bounding_box()
        assert logo["height"] <= 50 and logo["width"] <= 105
        assert page.locator(".company-workspace-label").is_visible()
        page.set_viewport_size({"width": 500, "height": 900})
        assert len(grid.evaluate("(e) => getComputedStyle(e).gridTemplateColumns.split(' ')")) == 2
        browser.close()
