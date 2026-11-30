"""Regression for the screenshot: list page is not a company."""
from prospecting import Radar,tavily_companies
def test_directory_records_have_own_contact_fields():
    q=Radar(city='Paulista',uf='PE',segment='Supermercados')
    raw={'results':[{'title':'PAULISTA 24 HORAS','url':'https://example.org/directory','content':'''Mercado Alfa Ltda.

Endereço: Av. Exemplo, 2121 - Janga, Paulista/PE

Telefone: (81) 3434–1519

CNPJ: 06.990.590/0001-23

Supermercado Beta

Endereço: Av. Exemplo, 95 - Paulista/PE

Telefone: (81) 99677-5790

E-mail: contato@beta.example.com

Site: https://beta.example.com

Hiper Mercado Gama

Endereço: Rua Exemplo, 67 - Paulista/PE

Telefone: (81) 98595-2616
'''},{'title':'TOTAL DE LOJAS CADASTRADAS ATÉ 25/05/2026 668','url':'https://example.org/stat','content':'Paulista - PE. 668 lojas cadastradas.'},{'title':'Empresas em Paulista/PE','url':'https://example.org/list','content':'Paulista - PE. Consulte todos os negócios.'}]}
    rows=tavily_companies(raw,q);assert len(rows)==3,rows
    by={x['name']:x for x in rows}
    a=by['Mercado Alfa Ltda.'];b=by['Supermercado Beta'];c=by['Hiper Mercado Gama']
    assert a['cnpj']=='06990590000123' and a['phone']=='(81) 3434–1519' and '2121' in a['address']
    assert b['phone']=='(81) 99677-5790' and b['email']=='contato@beta.example.com' and b['website']=='https://beta.example.com'
    assert not b['cnpj'] and not c['cnpj'] and not c['email'] and '67' in c['address']
    assert len({p['id'] for p in rows})==3
    assert b['fieldSources']['email']=='https://example.org/directory'
def test_full_source_fills_missing_fields_and_rejects_other_city():
    q=Radar(city='Paulista',uf='PE',segment='Academias')
    raw={'results':[{'title':'7Fit – Paulista – Wellhub','url':'https://example.org/gym','content':'7Fit em Paulista - PE.','raw_content':'7Fit\nEndereço: Rua Exemplo, 10, Paulista - PE\nTelefone: (81) 98551-4873\nCNPJ: 06.990.590/0001-23\nE-mail: contato@example.org'},{'title':'Academia B – São Paulo','url':'https://example.org/b','content':'Avenida Paulista, São Paulo - SP.'}]}
    rows=tavily_companies(raw,q);assert len(rows)==1,rows
    assert rows[0]['name']=='7Fit' and rows[0]['cnpj']=='06990590000123' and rows[0]['email']=='contato@example.org'
def test_directory_without_local_evidence_is_not_combined():
    q=Radar(city='Paulista',uf='PE',segment='Supermercados')
    raw={'results':[{'title':'Empresas em Paulista/PE','url':'https://example.org/list','content':'Mercado Alfa\nEndereço: Rua Exemplo, Recife - PE\nTelefone: (81) 3434-1519\nMercado Beta\nEndereço: Rua Exemplo, Paulista - PE\nTelefone: (81) 99677-5790'}]}
    rows=tavily_companies(raw,q);assert len(rows)==1 and rows[0]['name']=='Mercado Beta'
