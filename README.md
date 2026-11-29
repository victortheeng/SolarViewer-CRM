# SolarViewer CRM

**Gestão comercial e inteligência aplicada ao setor de energia solar.**

![Python](https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-Backend-009688?logo=fastapi&logoColor=white)
![JavaScript](https://img.shields.io/badge/JavaScript-Frontend-F7DF1E?logo=javascript&logoColor=black)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL-Database-4169E1?logo=postgresql&logoColor=white)
![Docker](https://img.shields.io/badge/Docker-Deploy-2496ED?logo=docker&logoColor=white)
![Versão](https://img.shields.io/badge/Versão-23.10-555555)

## Sobre o projeto

Desenvolvi o SolarViewer CRM em parceria com Davi Heleno, com o objetivo de centralizar processos comerciais e técnicos de empresas de energia solar em uma única plataforma.

Nossa proposta foi ir além de um CRM convencional: reunir o acompanhamento de oportunidades, a elaboração de propostas comerciais e a estimativa de geração e retorno financeiro de sistemas fotovoltaicos. Buscamos reduzir a dependência de planilhas isoladas e facilitar o acesso às informações necessárias para a tomada de decisões.

## Funcionalidades

| Módulo | Recursos |
| --- | --- |
| CRM | Cadastro e acompanhamento de leads, organização em quadro, alertas e arquivamento. |
| Funil comercial | Acompanhamento de oportunidades em seis etapas. |
| Propostas | Elaboração em duas etapas, seleção de equipamentos, modelos personalizados de PDF, validade e bloqueio após finalização. |
| Financeiro | Configuração de custos, margens, condições de pagamento e parâmetros comerciais por empresa. |
| Calculadora fotovoltaica | Estimativa de potência instalada, geração, economia e payback com base em premissas configuráveis. |
| Geolocalização | Consulta de dados solares via NASA POWER por município ou coordenadas, com mapas OpenStreetMap. |
| Administração | Configurações empresariais, controle de acesso e recursos de segurança. |

## Arquitetura e tecnologias

Estruturamos a aplicação com uma API em Python, uma interface web e uma camada de persistência baseada em SQLAlchemy. Essa organização permite utilizar SQLite no ambiente local e preparar a aplicação para PostgreSQL em hospedagem.

```mermaid
flowchart TD
    A[Interface web - HTML, CSS e JavaScript] --> B[API REST - FastAPI]
    B --> C[Regras comerciais e cálculos solares]
    B --> D[SQLAlchemy]
    D --> E[(SQLite / PostgreSQL)]
    B --> F[Integrações externas]
    F --> G[NASA POWER]
    F --> H[Serviços de mapas]
    C --> I[Propostas em PDF - ReportLab]
```

| Tecnologia | Aplicação |
| --- | --- |
| Python e FastAPI | Backend, rotas e regras de negócio |
| HTML, CSS e JavaScript | Interface web |
| SQLAlchemy | Persistência e acesso ao banco |
| SQLite e PostgreSQL | Armazenamento de dados |
| ReportLab | Geração de documentos PDF |
| Argon2 e Cryptography | Proteção de senhas e credenciais |
| Pytest | Testes automatizados |
| Docker e Uvicorn | Ambiente de execução e preparação para implantação |

## Desafios de desenvolvimento

Durante a evolução do SolarViewer, trabalhamos na integração de diferentes módulos e na organização das regras comerciais, considerando particularidades do setor fotovoltaico. Entre os pontos técnicos do projeto estão:

- Manter os parâmetros de custos, margens e geração independentes por empresa.
- Integrar dados externos de irradiação solar aos cálculos, distinguindo valores consultados de premissas configuradas.
- Preservar propostas finalizadas e permitir a personalização de documentos comerciais.
- Organizar configurações sensíveis por variáveis de ambiente, sem expor credenciais no repositório.
- Preparar o sistema para execução em diferentes ambientes.

## Executando localmente

Requisitos: Git e Python 3.12. A partir do código-fonte completo, execute:

```bash
git clone https://github.com/victortheeng/SolarViewer-CRM.git
cd SolarViewer-CRM
python -m venv .venv
```

Ative o ambiente virtual:

**Windows (PowerShell)**

```powershell
.venv\Scripts\Activate.ps1
```

**Linux / macOS**

```bash
source .venv/bin/activate
```

Instale as dependências, gere a configuração local e inicie o servidor:

```bash
python -m pip install -r requirements.txt
python configurar_local.py
python -m uvicorn server:app --host 127.0.0.1 --port 8000
```

Acesse [http://127.0.0.1:8000](http://127.0.0.1:8000).

O arquivo `.env.example` serve como referência de configuração. O arquivo `.env` gerado localmente não deve ser publicado. Integrações externas podem exigir credenciais próprias.

## Testes e validação

```bash
python -m pytest -q
```

A documentação da versão V23.10 registra **93 testes automatizados aprovados**, além de verificação de sintaxe JavaScript e testes de interface em Chromium, incluindo navegação, configurações, calculadora e visualização em largura de celular. Os serviços NASA e de cartografia foram simulados nos testes de interface. Esses resultados são os registrados no pacote original, não uma nova execução de testes neste repositório.

## Hospedagem e segurança

O projeto inclui Dockerfile e configurações para implantação. Para disponibilização em produção, é necessário configurar banco persistente, HTTPS, credenciais, chave de criptografia e autenticação multifator administrativa, além de validar as integrações e o ambiente de hospedagem.

O repositório público tem finalidade de portfólio e não deve conter dados reais de clientes, backups ou chaves privadas.

## Status do projeto

**V23.10 — versão consolidada, em desenvolvimento e preparação para hospedagem.**

O catálogo de demonstração contém equipamentos fictícios; integrações reais com fornecedores dependem de autorização. Os cálculos fotovoltaicos são estimativas comerciais e não substituem o dimensionamento elétrico detalhado ou o projeto de engenharia. A homologação em produção permanece pendente.

## Desenvolvedores

Projeto desenvolvido em colaboração por:

- **[Victor Guilherme](https://github.com/victortheeng)**
- **Davi Heleno**

Com o SolarViewer, buscamos aplicar desenvolvimento full stack, integração de APIs, banco de dados e regras de negócio à resolução de problemas do setor de energia solar.
