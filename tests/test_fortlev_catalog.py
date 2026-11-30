import pytest
from fortlev_catalog import normalize_component, compatible, parse_catalog

def component():
    return {"id":"abc","name":"Inversor","code":"SKU","family":"inverter","manufacturer":{"name":"Marca"},"tech_data":{"output":{"nominal_power":5000,"ac_phases":[1],"ac_nominal_voltages":[220]},"input":{"max_pv_power":7500},"technology":"string"},"erp_infos":[{"distribution_center":"wrong","single_price":1,"available_to_reserve":99,"is_active":True},{"distribution_center":"right","single_price":3000,"available_to_reserve":8,"is_active":True}]}

def test_center_and_price():
    p=normalize_component(component(),"right")
    assert p["price"]==3000 and p["stock"]==8 and p["power"]==5000
    assert p["brand"]=="Marca"

def test_unknown_stock_price_not_invented():
    p=normalize_component(component(),"missing")
    assert p["price"] is None and p["stock"] is None

def test_compatibility():
    p=normalize_component(component(),"right")
    assert compatible(p,1,220,"On-grid",7000)
    assert not compatible(p,3,220,"On-grid",7000)
    assert not compatible(p,1,380,"On-grid",7000)
    assert not compatible(p,1,220,"On-grid",8000)
    assert not compatible(p,1,220,"Híbrido",7000)

def test_excel_catalog():
    import io
    from openpyxl import Workbook
    w=Workbook(); w.active.append(["SKU","Nome","Tipo","Marca","Modelo","Potência W","Preço","Estoque"])
    w.active.append(["A1","Painel","Módulo","X","A",620,500,0])
    b=io.BytesIO();w.save(b)
    assert parse_catalog(b.getvalue())[0]["stock"]==0
