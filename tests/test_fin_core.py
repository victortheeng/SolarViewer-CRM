"""As regras de conferência e mensalidade existem no servidor e no navegador. O mesmo caso precisa dar o mesmo resultado."""
import json, random, shutil, subprocess, sys
from pathlib import Path
import pytest
ROOT = Path(__file__).parents[1]
sys.path.insert(0, str(ROOT))
import fin_core as C
from finance_flow import pix_code

OFX = '''OFXHEADER:100
<OFX><BANKMSGSRSV1><STMTTRNRS><STMTRS><CURDEF>BRL<BANKACCTFROM><BANKID>341<ACCTID>12345-6<ACCTTYPE>CHECKING</BANKACCTFROM><BANKTRANLIST>
<STMTTRN><TRNTYPE>CREDIT<DTPOSTED>20261219100000[-3:BRT]<TRNAMT>1850.00<FITID>A1<MEMO>PIX RECEBIDO MARIA SOUZA &amp; CIA</STMTTRN>
<STMTTRN><TRNTYPE>DEBIT</TRNTYPE><DTPOSTED>20261220</DTPOSTED><TRNAMT>-20,50</TRNAMT><FITID>A1</FITID><MEMO>TARIFA</MEMO></STMTTRN>
<STMTTRN><TRNTYPE>DEBIT</TRNTYPE><DTPOSTED>20261220</DTPOSTED><TRNAMT>-20,50</TRNAMT><FITID>A1</FITID><MEMO>TARIFA</MEMO></STMTTRN>
</BANKTRANLIST><LEDGERBAL><BALAMT>5000.10<DTASOF>20261220</LEDGERBAL></STMTRS></STMTTRNRS></BANKMSGSRSV1></OFX>'''
CSV = 'Extrato\nConta ;1\n\nData Lançamento;Histórico;Descrição;Valor;Saldo\n19/12/2026;Pix recebido;MARIA SOUZA;1.850,00;5.000,00\n20/12/2026;Pix enviado;Loja;-20,50;4.979,50\n20/12/2026;Pix enviado;Loja;-20,50;4.959,00'
NUBANK = 'Data,Valor,Identificador,Descrição\n19/12/2026,1850.00,64f-1,"Transferência recebida pelo Pix, MARIA"\n20/12/2026,-20.50,64f-2,Tarifa'


def cases():
    rnd, names = random.Random(7), ['Maria Souza', 'João Lima', 'Padaria Nova', 'Ana Souza', 'Posto Sol']
    out = []
    for _ in range(300):
        txs = []
        for i in range(rnd.randint(0, 7)):
            paid = rnd.random() < .25
            txs.append({'id': f'{i}{rnd.randrange(16**9):09x}', 'name': rnd.choice(['Parcela 1', 'Venda solar', 'Aluguel', 'Energia Neoenergia']), 'clientName': rnd.choice(names + ['']), 'type': rnd.choice(['Entrada', 'Saída']), 'amount': rnd.choice([100, 150.5, 1850]), 'due': rnd.choice(['', '2026-12-15', '2026-12-20', '2026-11-01']), 'paid': paid, 'settledOn': '2026-12-19' if paid else '', 'status': rnd.choice(['Previsto', 'Cancelado', '']) if not paid else 'Pago'})
        lines = []
        for i in range(rnd.randint(1, 6)):
            t = rnd.choice(['PIX RECEBIDO ' + rnd.choice(names).upper(), 'TARIFA PACOTE 12', 'ENERGIA NEOENERGIA', 'TED 123'])
            if txs and rnd.random() < .15:
                t += ' ' + C.code(rnd.choice(txs)).upper()
            lines.append({'id': f'l{i}', 'day': rnd.choice(['2026-12-16', '2026-12-19', '2026-12-21']), 'amount': rnd.choice([10000, -10000, 15050, -15050, 185000]), 'text': t, 'doc': ''})
        out.append({'lines': lines, 'txs': txs, 'rules': [{'key': 'tarifa pacote', 'dir': 'out', 'name': 'Tarifa', 'category': 'Banco'}]})
    return out


@pytest.mark.skipif(not shutil.which('node'), reason='precisa do Node')
def test_browser_and_server_agree():
    q = {'match': cases(), 'part': [[100, 40], [100, 100], [100, 0], [10.01, 3.337]], 'keys': ['TARIFA PACOTE 12/2026 PJ X', 'Pix enviado: João'],
         'dues': [{'today': t, 'sub': {'monthly': m, 'start': s, 'nextDue': n, 'status': st}} for t in ('2026-12-22', '2027-02-28') for m in (90, 0) for s in ('2026-01-31', '', '2027-01-15') for n in ('', '2026-02-28', '2027-01-31') for st in ('Ativa', 'Pausada', '')],
         'pix': [{'key': '123e4567-e12b-12d1-a456-426655440000', 'name': 'Fulano de Tal', 'city': 'BRASILIA'}, {'key': '+5581999990000', 'name': 'Solar & Água Ltda', 'city': 'Jaboatão dos Guararapes', 'amount': 1234.5, 'txid': 'svabc'}],
         'codes': ['34191.79001 01043.510047 91020.150008 1 96610000014500', '123', ''], 'files': [OFX, CSV, NUBANK, 'nada'],
         'forecast': [[100000, [{'id': 'a', 'type': 'Saída', 'amount': 1500, 'due': '2026-12-25'}, {'id': 'b', 'type': 'Entrada', 'amount': 800, 'due': '2026-12-28'}, {'id': 'c', 'type': 'Entrada', 'amount': 50, 'due': '2026-12-01'}, {'id': 'd', 'type': 'Entrada', 'amount': 70}, {'id': 'e', 'type': 'Saída', 'amount': 100, 'due': '2026-12-01'}], '2026-12-22', 30]]}
    r = subprocess.run(['node', str(ROOT / 'tests/fin_core_runner.js')], input=json.dumps(q), capture_output=True, text=True, timeout=60, cwd=ROOT / 'tests')
    assert r.returncode == 0, r.stderr
    js = json.loads(r.stdout)
    assert js['match'] == [C.reconcile(c['lines'], c['txs'], c['rules']) for c in q['match']]
    assert {p['do'] for m in js['match'] for p in m} == {'match', 'rule', 'ask'}
    assert js['dues'] == [C.dues(c['sub'], c['today']) for c in q['dues']]
    assert js['part'] == [C.split_part(*c) for c in q['part']]
    assert js['keys'] == [C.rule_key(k) for k in q['keys']]
    # exemplo publicado no manual do Banco Central
    assert js['pix'][0] == '00020126580014br.gov.bcb.pix0136123e4567-e12b-12d1-a456-4266554400005204000053039865802BR5913Fulano de Tal6008BRASILIA62070503***63041D3D'
    assert js['pix'][1] == pix_code('+5581999990000', 'Solar & Água Ltda', 'Jaboatão dos Guararapes', 123450, 'svabc')
    ofx, csv, nu, none = js['files']
    assert [(x['day'], x['amount']) for x in ofx['rows']] == [('2026-12-19', 185000), ('2026-12-20', -2050), ('2026-12-20', -2050)] and len({x['fitid'] for x in ofx['rows']}) == 3
    assert ofx['balance'] == 500010 and ofx['balanceDay'] == '2026-12-20' and ofx['rows'][0]['text'].endswith('SOUZA & CIA')
    assert [x['amount'] for x in csv['rows']] == [185000, -2050, -2050] and csv['balance'] == 495900 and len({x['fitid'] for x in csv['rows']}) == 3
    assert [x['amount'] for x in nu['rows']] == [185000, -2050] and 'MARIA' in nu['rows'][0]['text'] and not none['rows']
    assert js['codes'][0] and js['codes'][0]['amount'] == 145 and js['codes'][1:] == [None, None]
    f = js['forecast'][0]
    assert f['low'] == {'day': '2026-12-25', 'value': -60000} and f['end'] == 20000 and f['skip'] == {'late': 5000, 'undated': 7000}


def test_only_sure_matches_are_automatic():
    line = {'id': 'l', 'day': '2026-12-20', 'amount': 15000, 'text': 'PIX RECEBIDO CARLA DIAS', 'doc': ''}
    tx = lambda i, who, due: {'id': i, 'name': 'Parcela', 'clientName': who, 'type': 'Entrada', 'amount': 150, 'due': due}
    assert C.reconcile([line], [tx('a', 'Carla Dias', '2026-12-10'), tx('b', 'Pedro', '2026-12-20')], [])[0]['tx'] == 'a'
    # dinheiro de um nome que não aparece em nenhuma conta: pergunta, mesmo com o valor igual
    assert C.reconcile([{**line, 'text': 'PIX RECEBIDO'}], [tx('b', 'Pedro', '2026-12-20')], [])[0]['do'] == 'ask'
    assert C.reconcile([line], [tx('a', 'Carla Dias', '2026-12-10'), tx('b', 'Carla Dias', '2026-12-20')], [])[0]['do'] == 'ask'
    # parcelas iguais do mesmo cliente: vale a do mês
    assert C.reconcile([line], [tx('a', 'Carla Dias', '2026-11-20'), tx('b', 'Carla Dias', '2026-12-18'), tx('c', 'Carla Dias', '2027-01-18')], [])[0]['tx'] == 'b'
