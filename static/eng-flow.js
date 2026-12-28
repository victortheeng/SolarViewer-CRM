/* Engenharia V800: definição única da esteira. O navegador lê este arquivo e o servidor (eng_core.py) também,
   por isso o conteúdo entre as chaves precisa ser JSON válido. Mudou etapa, foto, documento ou mensagem? É só aqui. */
self.ENG_FLOW={
 "version":800,
 "phases":[
  {"id":"visita","name":"Visita técnica","short":"Visita","client":"Visita técnica","about":"Um técnico vai até o local conferir o telhado, a entrada de energia e onde o inversor vai ficar."},
  {"id":"projeto","name":"Projeto","short":"Projeto","client":"Projeto de engenharia","about":"Nossa engenharia desenha o sistema e prepara os documentos que a concessionária exige."},
  {"id":"parecer","name":"Homologação","short":"Homologação","client":"Aprovação da concessionária","about":"A concessionária de energia analisa o projeto. O prazo desta etapa é dela, e nós acompanhamos de perto."},
  {"id":"materiais","name":"Materiais","short":"Materiais","client":"Equipamentos","about":"Separamos e recebemos os módulos, o inversor e o restante do material da sua obra."},
  {"id":"instalacao","name":"Instalação","short":"Instalação","client":"Instalação","about":"Nossa equipe monta o sistema na sua casa e testa tudo antes de sair."},
  {"id":"vistoria","name":"Vistoria e medidor","short":"Vistoria","client":"Vistoria e troca do medidor","about":"A concessionária confere a instalação e troca o medidor por um que conta a energia que você gera."},
  {"id":"ligada","name":"Usina ligada","short":"Ligada","client":"Usina ligada","about":"A partir daqui o seu sistema gera energia."}
 ],
 "days":{"visita":5,"projeto":5,"parecer":15,"materiais":15,"instalacao":10,"vistoria":5},
 "roofs":["Cerâmico","Fibrocimento","Metálico","Laje","Solo","Outro"],
 "structures":["Madeira","Metálica","Concreto"],
 "shadows":["Nenhuma","Parcial","Muita"],
 "entries":["Monofásico","Bifásico","Trifásico"],
 "yesno":["Sim","Não"],
 "surveyRequired":["roof","structure","shadow","entry","breaker","cable","distRoof","distPanel"],
 "surveyFields":{
  "roofWidth":"Largura útil da face principal (m)","roofLength":"Comprimento útil da face principal (m)","match":"Conferência do estudo",
  "roof":"Tipo de telhado","structure":"Estrutura do telhado","tilt":"Inclinação (graus)","shadow":"Sombra","sea":"Perto do mar (até 500 m)",
  "entry":"Padrão de entrada","breaker":"Disjuntor geral (A)","cable":"Cabo de entrada (mm²)","ground":"Tem aterramento",
  "distRoof":"Do telhado até o inversor (m)","distPanel":"Do inversor até o quadro (m)","wifi":"Wi-Fi chega no inversor","notes":"Observações"
 },
 "surveyPhotos":[
  {"id":"telhado","name":"Telhado onde vão os módulos","admin":"roof"},
  {"id":"estrutura","name":"Estrutura por baixo do telhado"},
  {"id":"padrao","name":"Padrão de entrada"},
  {"id":"medidor","name":"Medidor com o número legível","admin":"meter"},
  {"id":"disjuntor","name":"Disjuntor geral"},
  {"id":"quadro","name":"Quadro de distribuição"},
  {"id":"local_inversor","name":"Parede do inversor"}
 ],
 "projectDocs":[
  {"id":"unifilar","name":"Diagrama unifilar"},
  {"id":"memorial","name":"Memorial descritivo"},
  {"id":"formulario","name":"Formulário de solicitação de acesso"},
  {"id":"art","name":"ART ou TRT assinada"},
  {"id":"inmetro","name":"Registro Inmetro do inversor"},
  {"id":"compensacao","name":"Lista de compensação","when":"beneficiaries"}
 ],
 "artStatus":["A emitir","Aguardando pagamento","Paga"],
 "rejectReasons":[
  "Dados do titular ou da UC diferentes da conta",
  "ART ou formulário sem assinatura",
  "Documento faltando",
  "Procuração do titular faltando",
  "Lista de compensação errada ou faltando",
  "Disjuntor ou ramal de entrada diferente do local",
  "Potência dos módulos ou do inversor errada",
  "Certificado do inversor",
  "Diagrama unifilar",
  "Outro"
 ],
 "inspectionReasons":[
  "Placa de advertência faltando",
  "Tempo de reconexão do inversor abaixo de 180 s",
  "Disjuntor ou ramal diferente do projeto",
  "Padrão de entrada fora da norma",
  "Sem acesso ao padrão ou ao inversor",
  "Outro"
 ],
 "installChecks":[
  {"id":"estrutura","name":"Estrutura fixada e telhado vedado"},
  {"id":"modulos","name":"Módulos presos e com torque conferido"},
  {"id":"cc","name":"Strings conferidas: polaridade e tensão"},
  {"id":"protecoes","name":"Proteções CC e CA montadas"},
  {"id":"aterramento","name":"Aterramento ligado e medido"},
  {"id":"inversor","name":"Inversor configurado, com reconexão de 180 s ou mais"},
  {"id":"placa","name":"Placa de advertência no padrão"},
  {"id":"monitoramento","name":"Monitoramento conectado e testado"}
 ],
 "installPhotos":[
  {"id":"i_modulos","name":"Módulos instalados"},
  {"id":"i_inversor","name":"Inversor ligado"},
  {"id":"i_quadro","name":"Quadro de proteção"},
  {"id":"i_placa","name":"Placa de advertência"}
 ],
 "fileCats":{"grid_identity":"Identificação do titular / procuração","grid_receipt":"Comprovante de protocolo","grid_response":"Resposta e exigências da concessionária","grid_inspection":"Relatório ou protocolo de vistoria","grid_connection":"Comprovante de conexão","diario":"Diário de obra","parecer":"Parecer da concessionária","boleto_art":"Boleto da ART","cliente":"Enviado pelo cliente","nota":"Nota de compra","outro":"Outro"},
 "messages":[
  {"id":"inicio","name":"Link da obra para o cliente","on":true,"text":"Olá, {nome}! Aqui é da {empresa}. Neste link você acompanha a sua obra solar inteira: o que já foi feito, o que falta e a data de cada etapa. Guarde esta mensagem: {link}"},
  {"id":"visita_agendada","name":"Visita técnica marcada","on":true,"text":"{nome}, sua visita técnica está marcada para {data}{hora}. O técnico é {tecnico}. Neste link você confirma e acompanha a obra inteira, com a data de cada etapa: {link}"},
  {"id":"visita_lembrete","name":"Lembrete na véspera da visita","on":true,"text":"{nome}, passando para lembrar: amanhã, {data}{hora}, é a sua visita técnica. Alguém precisa estar em casa para liberar o acesso ao telhado e ao quadro. {link}"},
  {"id":"a_caminho","name":"Equipe a caminho","on":true,"text":"{nome}, nossa equipe está a caminho da sua casa. {link}"},
  {"id":"visita_concluida","name":"Visita concluída","on":false,"text":"{nome}, a visita técnica foi concluída. Agora nossa engenharia faz o projeto do seu sistema. {link}"},
  {"id":"projeto_enviado","name":"Projeto enviado à concessionária","on":false,"text":"{nome}, seu projeto foi enviado para a {concessionaria}. A resposta é esperada até {prazo}. {link}"},
  {"id":"parecer_ajuste","name":"Concessionária pediu ajuste","on":false,"text":"{nome}, a {concessionaria} pediu um ajuste no projeto. Já estamos corrigindo e você não precisa fazer nada. {link}"},
  {"id":"parecer_aprovado","name":"Projeto aprovado pela concessionária","on":true,"text":"Boa notícia, {nome}! A {concessionaria} aprovou o seu projeto. As próximas datas já estão no seu link: {link}"},
  {"id":"materiais_comprados","name":"Equipamentos comprados","on":false,"text":"{nome}, seus equipamentos foram comprados. A chegada está prevista para {prazo}. {link}"},
  {"id":"entrega_a_caminho","name":"Equipamentos a caminho","on":false,"text":"{nome}, seus equipamentos estão a caminho, com previsão para {prazo}. {link}"},
  {"id":"materiais_entregues","name":"Equipamentos recebidos","on":false,"text":"{nome}, os equipamentos chegaram e foram conferidos. O próximo passo é a instalação. {link}"},
  {"id":"instalacao_agendada","name":"Instalação marcada","on":true,"text":"{nome}, sua instalação está marcada para {data}, com duração de {dias}. Confirme ou peça outra data aqui: {link}"},
  {"id":"instalacao_lembrete","name":"Lembrete na véspera da instalação","on":true,"text":"{nome}, amanhã, {data}, começa a sua instalação. Deixe livre o acesso ao telhado e ao quadro de energia. {link}"},
  {"id":"diario","name":"Foto nova da obra","on":false,"text":"{nome}, tem novidade da sua obra: {texto} {link}"},
  {"id":"instalacao_concluida","name":"Instalação concluída","on":false,"text":"{nome}, a instalação terminou. Falta só a vistoria da {concessionaria} para ligar a sua usina. {link}"},
  {"id":"vistoria_solicitada","name":"Vistoria pedida","on":true,"text":"{nome}, pedimos a vistoria da {concessionaria}. Ela deve ir até a sua casa até {prazo}, então deixe alguém para abrir. {link}"},
  {"id":"vistoria_ajuste","name":"Vistoria pediu ajuste","on":false,"text":"{nome}, a {concessionaria} pediu um ajuste na vistoria. Vamos corrigir e pedir uma nova. {link}"},
  {"id":"usina_ligada","name":"Usina ligada","on":true,"text":"{nome}, sua usina está ligada e gerando energia! Conte como foi a sua experiência: {link}"},
  {"id":"pendencia","name":"Precisa de algo do cliente","on":true,"text":"{nome}, precisamos de você para seguir com a obra: {texto}. Dá para resolver por aqui: {link}"},
  {"id":"pendencia_lembrete","name":"Lembrete do que falta do cliente","on":true,"text":"{nome}, ainda falta: {texto}. Assim que você enviar, a obra continua. {link}"},
  {"id":"resposta","name":"Resposta a uma dúvida","on":true,"text":"{nome}, respondemos a sua dúvida: {texto} {link}"},
  {"id":"sem_novidade","name":"Notícia quando a obra fica dias sem mudar","on":false,"text":"{nome}, sua obra segue em andamento. Etapa atual: {etapa}. {texto} {link}"}
 ],
 "auto":[
  {"id":"clientFixes","name":"Adequação do cliente vira item para ele resolver no link","on":true},
  {"id":"startProject","name":"Visita aprovada abre o projeto com prazo e projetista","on":true},
  {"id":"cables","name":"Medidas da visita entram na lista de materiais como cabo","on":true},
  {"id":"plant","name":"Usina ligada entra no monitoramento do pós-venda","on":true},
  {"id":"invite","name":"Técnico e equipe recebem por e-mail o convite na agenda quando a data é marcada ou muda","on":true}
 ],
 "links":{"utility":"https://gdneoenergiapernambuco.neoenergia.com/","art":"https://www.creape.org.br/","inmetro":"http://registro.inmetro.gov.br/consulta/"},
 "quietDays":7
};
