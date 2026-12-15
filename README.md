# OpenAI Personalizado para Home Assistant

Integração personalizada para usar agentes de conversa e tarefas de IA da OpenAI no Home Assistant, com OpenAI ou ElevenLabs para transcrição e síntese de voz.

## Instalação pelo Marketplace

Requer Home Assistant Core 2026.11.2 ou posterior.

1. Abra o [OpenAI Personalizado no Marketplace](https://my.home-assistant.io/redirect/marketplace_repository/?owner=caduosmarini&repository=hass-openai&category=integration).
2. Conecte o GitHub se solicitado. Também é possível adicionar `caduosmarini/hass-openai` em **Configurações → Marketplace → Adicionar por link**.
3. Selecione **Instalar**. Ao abrir a configuração da integração, informe a chave da API. A chave da ElevenLabs é opcional.

## Instalação manual

1. Copie a pasta `custom_components/hass_openai` para `/config/custom_components/hass_openai` na sua instalação.
2. Reinicie o Home Assistant.
3. Em **Configurações → Dispositivos e serviços → Adicionar integração**, procure **OpenAI Personalizado** e informe a chave da API. [Como criar uma chave de API da OpenAI](https://www.home-assistant.io/integrations/openai_conversation/#prerequisites).
4. Para usar o agente no Assist, selecione a entidade de conversa da integração personalizada em **Configurações → Assistentes de voz**.

O domínio `hass_openai` permite instalar a integração ao lado da oficial. As entradas de configuração são independentes.

## Painel OpenAI Personalizado

Administradores podem abrir **OpenAI Personalizado** na barra lateral e escolher a conta e o agente de conversa ou relay que desejam editar. Para adicionar uma conta, agente ou relay, use **Configurações → Dispositivos e serviços**.

- **Modelos e provedores** permite escolher uma conexão e um modelo por perfil. Em conversa, a conexão e o modelo do Decisions são independentes do modelo principal. Cadastre as credenciais de cada serviço em **Configurações → Dispositivos e serviços → Adicionar integração → OpenAI Personalizado**. Para reutilizar um agente existente, marque **Adicionar apenas a conexão**.
- Na aba **Perfis de voz**, edite o prompt base da síntese, cadastre perfis e escolha o perfil ativo. O dispositivo de síntese também tem um link para abrir essa aba. A entidade **Perfil de voz** fica no dispositivo de síntese principal da conexão e aceita a ação `select.select_option`. A opção **Padrão** usa só o prompt base. O perfil ativo vale para as novas respostas dos agentes de conversa e para a síntese na mesma conexão. Modelos OpenAI com suporte a instruções, incluindo Realtime, recebem o prompt de síntese e o perfil. Com ElevenLabs, DeepSeek, TTS-1 e TTS-1 HD, o perfil é aplicado ao texto gerado pelo agente de conversa.
- Para usar DeepSeek na conversa, cadastre a chave do DeepSeek com a URL base `https://api.deepseek.com` e o protocolo **Automático**. No perfil de conversa, selecione essa conexão e `deepseek-flash` (ou outro modelo do DeepSeek). Em **Decisions**, selecione a conexão OpenAI e o modelo de avaliação. [Documentação do DeepSeek](https://api-docs.deepseek.com/)
- Também é possível escolher DeepSeek na triagem e na avaliação de tarefas. Nesse caso, o modelo estima a confiança das opções por JSON, em vez de usar a API Decisions da OpenAI. As chamadas identificam essa diferença no painel. [Saída JSON do DeepSeek](https://api-docs.deepseek.com/guides/json_mode/)
- DeepSeek pode transcrever áudio em português. A síntese oferece as vozes Stella e Tide, com idiomas publicados que não incluem português. O Relay Realtime para o Echo usa uma conexão oficial da OpenAI. [Transcrição do DeepSeek](https://api-docs.deepseek.com/guides/asr/) · [Síntese do DeepSeek](https://api-docs.deepseek.com/guides/tts/)
- Em **Rotas**, configure os atalhos integrados e as rotas personalizadas. **Testar frase** usa a mesma seleção de frases exatas do agente e, se necessário, consulta o Decisions com a origem e o rascunho. A prévia não usa o histórico da conversa nem executa ações.
- Em **Rotas personalizadas**, adicione uma pergunta para cada tipo de pedido, como *Aquecedores do quarto* ou *Luzes da sala*. Use **Cômodos de origem** ou **Dispositivos de origem** para limitar onde a pergunta aparece. A triagem escolhe uma pergunta elegível e a chamada seguinte avalia só as opções dela. Cada opção pode responder com um texto pronto, renderizar uma resposta Jinja, executar um script exposto ao Assist ou encaminhar à conversa normal. Scripts exigem **Controle de dispositivos**.
- Os filtros de cada opção continuam valendo dentro da pergunta. Na escolha da ação, **Incluir contexto da conversa** envia as instruções renderizadas do agente e o histórico disponível junto com a fala atual. As configurações anteriores continuam em **Pergunta existente**.
- **Permissões** restringe o que cada satélite pode controlar antes da execução de uma ação.

### Restringir o controle por satélite ou cômodo

Abra **Permissões** no perfil de conversa, ative **Ativar restrições** e adicione uma regra. Escolha os dispositivos ou cômodos de origem e os destinos por entidade, dispositivo ou cômodo. Use **Permitir só estes destinos** para limitar o controle à lista, ou **Bloquear estes destinos** para impedir o controle da lista. O destino precisa estar em todas as listas de permissão aplicáveis. Qualquer bloqueio prevalece. Uma lista de permissão vazia bloqueia todo o controle para a origem selecionada. A opção vem desativada e origens sem regra continuam com o comportamento do perfil.

Nas regras de permissão, use **Destinos extras por voz** para ampliar os destinos dessa regra quando a voz cadastrada for reconhecida no próprio pedido. Configure o mesmo Assist Speaker ID com token no perfil de transcrição. A exceção vale para luzes, climatização, ventiladores, umidificadores, mídia e coberturas classificadas como cortina, persiana, toldo ou semelhantes. Bloqueios, permissões do Home Assistant e restrições dos outros destinos continuam valendo. O histórico indica quais regras disponibilizaram a exceção.

Nas configurações do assistente de voz, escolha esse perfil como agente de conversa e desative **Preferir comandos locais**. Verifique o assistente associado a cada palavra de ativação do satélite. As permissões valem para os pedidos que chegam a este agente. O Assist nativo e o Relay Realtime têm caminhos próprios. Automações nativas com gatilho de frase são avaliadas antes do agente, inclusive com a preferência por comandos locais desativada. Para isolar o controle, restrinja a origem dessas automações ou desative-as.

O agente ainda pode usar o modelo para entender a frase. O código verifica as permissões antes de executar os atalhos e os comandos do modelo. Para origens restritas, o agente aceita controles diretos de luzes, interruptores, coberturas, ventiladores, climatização, umidificadores e players de mídia compatíveis expostos ao Assist. Grupos nativos do mesmo domínio exigem permissão para o grupo e cada membro. Scripts, cenas e operações indiretas, como delegar o controle ao Music Assistant, ficam indisponíveis nesse caminho. Use **Testar uma frase** para ver quando um atalho seria bloqueado sem executar a ação.

### Configuração pelo HA-MCP

No conector HA-MCP, use `ha_call_service` com `domain: hass_openai`, `return_response: true` e o nome do serviço abaixo. Os serviços exigem um administrador autenticado e usam os mesmos campos e validações do painel.

| Serviço | Dados da chamada |
| --- | --- |
| `list_profiles` | Nenhum. Retorna os IDs dos perfis de conversa e Relay Realtime. |
| `get_configuration` | `entry_id` e `subentry_id`. Retorna os campos editáveis e a revisão. |
| `test_phrase` | IDs do perfil e, para testar um atalho, `text` e opcionalmente `device_id`. Aceita `settings` ou `row_edit` como rascunho. |
| `update_configuration` | IDs do perfil, `revision` da leitura mais recente e `settings` ou `row_edit`. |

Para alterar as frases exatas de uma única cena, passe este `row_edit` em `data`, junto com os IDs e a revisão. `sentences` contém a lista completa de frases daquela cena, com uma frase por linha.

```json
{
  "section": "conversation_shortcuts",
  "collection": "scene_shortcuts",
  "operation": "update",
  "match": {"name": "Sala — Off"},
  "values": {"sentences": "apaga a luz\napaga a sala"}
}
```

Para cadastrar uma permissão em `settings` com `update_configuration`, use a estrutura abaixo. Substitua `ID_DO_SATELITE` pelo ID do dispositivo de origem e `bathroom` pelo ID do cômodo de destino.

```json
{
  "origin_control_policy": {
    "enabled": true,
    "rules": [
      {
        "name": "Voice só controla o banheiro",
        "source_devices": ["ID_DO_SATELITE"],
        "mode": "allow",
        "areas": ["bathroom"]
      }
    ]
  }
}
```
- **Prompts** edita as instruções gerais e as regras por cômodo ou dispositivo.
- **Inventário e tokens** ativa o inventário exposto ao Assist e estima os tokens das configurações em edição.
- **Relay Realtime** reúne o endereço do relay, o dispositivo de origem e os ajustes de sessão, como modelo, voz e transcrição. A troca da chave fica na tela **Reconfigurar** do relay.

## URL da API e Ultrafast

- **URL base da API**. Deixe em branco para usar `https://api.openai.com/v1`. Para um serviço compatível, informe a URL base completa (por exemplo, `https://api.exemplo.com/v1`) e a chave desse serviço. Para editar a URL de uma conta já criada, abra **Reconfigurar** na entrada da integração.
- **Ultrafast**. Na configuração do agente de conversa ou da tarefa de IA, desative as configurações recomendadas, selecione o modelo e escolha **Ultrafast** no nível de serviço. Na OpenAI, a opção aparece para os modelos compatíveis. Em um serviço alternativo, a disponibilidade depende do provedor e do modelo. [Modo Ultrafast da OpenAI](https://developers.openai.com/api/docs/guides/ultrafast-mode)

## Modelos para conversa e tarefas de IA

Ao adicionar ou reconfigurar um **Agente de conversa** ou uma **Tarefa de IA**, use o campo **Modelo** na primeira tela. As opções incluem GPT-6 Luna para comandos de voz e tarefas de rotina, GPT-6.2 Sol para uso geral e GPT-6.2 Astra para raciocínio complexo. Para usar um modelo fora da lista, digite o ID aceito pelo seu provedor nesse campo. [Catálogo da OpenAI](https://developers.openai.com/api/docs/models)

Com **Configurações recomendadas do modelo** habilitado, a integração usa os parâmetros padrão com o modelo que você selecionou. Desative essa opção para personalizar parâmetros, ferramentas e, nas tarefas de IA compatíveis, escolher o modelo de geração de imagens. A avaliação de tarefas usa a API Decisions, que aceita GPT-6 Luna na OpenAI. [Referência da API Decisions](https://developers.openai.com/api/reference/resources/decisions/methods/create)

## Instruções por cômodo e dispositivo

Ao adicionar ou reconfigurar um **Agente de conversa**, preencha **Instruções gerais** e abra **Instruções por cômodo** ou **Instruções por dispositivo** para adicionar regras. Escolha uma área ou um dispositivo cadastrado e escreva as instruções em texto. Você pode adicionar várias regras em cada seção.

As regras acompanham a origem do pedido. Se você falar com o satélite da cozinha para ligar a luz do quarto, valem as regras da cozinha e daquele satélite. Quando ambas se aplicam, o agente recebe as instruções do cômodo seguidas pelas do dispositivo. Pedidos sem dispositivo de origem usam as instruções gerais.

O campo **Instruções gerais** também aceita Jinja. Para escrever uma condição manual, `llm_context.device_id` fornece o ID do dispositivo de origem e `area_id()` consulta a área dele. Neste exemplo, `quarto` é o ID da área no Home Assistant.

```jinja
{% set origem = llm_context.device_id %}
{% if origem and area_id(origem) == 'quarto' %}
Responda em uma frase curta.
{% endif %}
```

## Avaliar antes de responder

Ao adicionar ou reconfigurar um **Agente de conversa**, abra **Avaliar antes de responder**, ative **Avaliar cada mensagem** e adicione as perguntas. A integração envia o texto do pedido atual e as perguntas em uma única chamada à API Decisions.

Para classificar a intenção, use o nome de variável `intencao`, a pergunta “Qual é a intenção do pedido?” e estas opções:

```text
controle_de_dispositivo: o pedido é para mudar o estado de um dispositivo
pergunta: o pedido é para obter uma informação
outra: o pedido tem outra finalidade
```

Em **Instruções gerais**, use o resultado no Jinja:

```jinja
{% if decisao.intencao == 'controle_de_dispositivo' %}
Interprete “aqui” como a área do dispositivo que recebeu o pedido.
{% elif decisao.intencao == 'pergunta' %}
Responda em até duas frases.
{% else %}
Responda normalmente.
{% endif %}
```

Para uma pergunta de sim ou não, deixe **Opções** em branco. O valor será a probabilidade estimada de “sim”, de 0 a 1. Por exemplo, para a variável `pediu_detalhes`, use `{% if (decisao.get('pediu_detalhes') | float(0)) >= 0.8 %}`. Se a avaliação falhar ou exceder três segundos, a conversa segue com as respostas da avaliação sem valor. Se o template não puder ser renderizado, o agente usa as instruções padrão do Home Assistant.

## Inventário e estimativa de tokens no agente de conversa

Ao adicionar ou reconfigurar um **Agente de conversa**, ative **Incluir inventário do Assist** para enviar ao modelo os IDs, nomes, apelidos e estados das entidades expostas ao Assist, agrupadas por cômodo. O inventário é atualizado a cada pedido e inclui a opção selecionada dos ajudantes `input_select`. O agente consulta as ferramentas disponíveis quando precisa de dados mais recentes ou quando vai executar um comando.

A tela estima os tokens das instruções gerais e do inventário. Para recalcular com as alterações do formulário, marque **Atualizar estimativa de tokens** e envie o formulário. As instruções específicas da origem, as ferramentas e o histórico contribuem para o total enviado ao modelo durante a conversa.

## Atalhos de conversa

Ao adicionar ou reconfigurar um **Agente de conversa**, abra **Atalhos de conversa** e marque **Ativar atalhos**. A opção **Responder perguntas sobre a hora local** atende perguntas diretas como “Que horas são?” usando o relógio e o fuso horário do Home Assistant.

- Em **Atalhos de temperatura**, escolha um sensor de temperatura exposto ao Assist. Descreva o pedido que corresponde àquele sensor, por exemplo “consultar a temperatura atual da sala”. A resposta usa a leitura e a unidade do sensor.
- Em **Atalhos de cena**, escolha um `input_select` exposto ao Assist e informe o texto exato da opção. Para a sala, você pode criar uma linha para “Calm Night” e outra para “Normal”. O agente precisa ter **Controle de dispositivos** em **Ferramentas de IA**.
- Em **Controles de mídia**, vincule o player exposto ao Assist ao dispositivo que ouve o comando. Com **Controle de dispositivos** ativo, “aumenta o volume” e “baixa o volume” mudam o nível em 10 pontos percentuais. “Coloca o volume em 37%” define o valor, inclusive quando a música está pausada, em players compatíveis.
- Em cada atalho, você pode informar frases completas, uma por linha. Se uma frase corresponder, o agente usa o atalho diretamente. Para outras formas de pedir, o Decisions escolhe entre os atalhos. Pedidos ambíguos, condicionais ou compostos seguem para o agente de conversa.
- Use **Cômodos de origem** ou **Dispositivos de origem** para limitar onde cada atalho vale. Se preencher ambos, basta a origem corresponder a um dos filtros. Por exemplo, selecione **Sala** na cena “Calm Night” para oferecê-la ao Decisions apenas quando o pedido vier de um dispositivo da Sala. Deixe os dois campos vazios para aceitar qualquer origem. Pedidos sem dispositivo de origem usam os atalhos sem filtro.

No painel **Rotas → Rotas personalizadas**, a ação **Responder com template Jinja** aceita, por exemplo, `Agora são {{ now().strftime('%H:%M') }}.` O modelo recebe `now()` no horário local do Home Assistant e o idioma em `language`. A resposta é gerada apenas quando a rota é selecionada. As operações que dependem de consultar ou controlar entidades usam os atalhos e scripts autorizados.

No pipeline do Assist, **Preferir tratar comandos localmente** deixa o agente nativo tentar primeiro. Os atalhos acima rodam quando o pedido chega ao **Agente de conversa** do OpenAI Personalizado. Um atalho local encerra o pedido sem chamar a OpenAI. No fluxo padrão, a triagem dos atalhos pode compartilhar a chamada com as perguntas de **Avaliar antes de responder**, enquanto couberem no lote.

### Decisions expandido

Em **Rotas → Decisions expandido**, ative o modo no agente escolhido. Em **Possibilidades por cômodo e teste de frase**, selecione a origem para ver as ações e consultas disponíveis e simular um pedido. As entidades precisam estar expostas ao Assist. O catálogo separa as consultas autorizadas pela permissão de leitura das ações de escrita, que exigem **Controle de dispositivos** e permissão de controle. A prévia valida a seleção sem acionar a entidade.

Em iluminação, pedidos simples de ligar ou desligar oferecem apenas ações dessa operação. Dimmers aceitam brilho absoluto em porcentagem e ajustes relativos em pontos percentuais quando o brilho atual está disponível. A temperatura de cor usa Kelvin e respeita os limites da luz. Luzes coloridas aceitam cores nomeadas. Os pedidos de efeito seguem para o agente de conversa. Cenas e scripts continuam disponíveis pelas rotas cadastradas.

Para usar um seletor (`select` ou `input_select`), nomeie o controle e a opção desejada. O catálogo mostra as opções atuais. Para um controle numérico (`number` ou `input_number`), nomeie o controle e peça a leitura, diga o valor desejado ou indique o incremento. O catálogo mostra os limites, o passo e a unidade configurada, quando houver.

`switch` e `input_boolean` aceitam pedidos de ligar, desligar e consultar estado. Em ventiladores, a velocidade, os ajustes percentuais e a oscilação aparecem conforme os recursos da entidade. `sensor` e `binary_sensor` oferecem consultas com unidade ou interpretação do estado, como janela aberta ou fechada.

Para operar uma entidade `timer`, mencione o nome dela. O catálogo pode oferecer início com duração explícita, pausa, cancelamento ou consulta de tempo restante. Um pedido genérico de temporizador continua disponível pelo mecanismo nativo do Assist.

O agente tenta primeiro as frases exatas. Para os demais pedidos, prepara o prompt Jinja antes da triagem. A triagem e a confirmação recebem o contexto do agente de conversa, incluindo as instruções do Assist, o inventário conforme a configuração e as permissões da origem, e o histórico da conversa. A primeira chamada de classificação escolhe o grupo. Na segunda, quando necessária, as opções de ação e alvo são as do grupo escolhido e o Decisions confirma também o valor entre os números extraídos da frase. A integração aplica os limites e o passo do aparelho depois da confirmação.

Quando o Decisions não confirma o grupo, a ação, o alvo ou um valor necessário, o agente de conversa recebe o pedido original e o contexto no mesmo turno. O agente tenta resolver o pedido e pode pedir esclarecimento se precisar de mais informação.

Ao pedir só para aumentar ou diminuir, o Decisions confirma a ação e o alvo. O ajuste padrão é de 1 grau na temperatura de climatização e de 10 pontos percentuais no brilho e no volume. Para os aparelhos de mídia, o catálogo inclui definir o nível de volume e, quando o volume atual está disponível, aumentar ou diminuir. Valores informados na frase continuam sujeitos à confirmação e aos limites do aparelho.

## Reconhecimento local de quem falou

O reconhecimento é opcional no perfil de transcrição. Use um serviço [Assist Speaker ID](https://github.com/witold-gren/home-assistant-assist-speaker-id) na rede local e cadastre amostras das pessoas que vão usar o Assist. O serviço roda em CPU e oferece uma distribuição para Home Assistant OS em ARM64. O cadastro pode ser feito pela integração do serviço ou pela API que recebe amostras WAV.

1. Nas opções do perfil de **Transcrição** do OpenAI Personalizado, informe a URL completa de identificação, por exemplo `http://192.168.1.50:10351/api/identify`. Preencha o token se o serviço exigir autenticação. Deixe a URL vazia para desativar.
2. Use o perfil de transcrição e o **OpenAI Personalizado** como agente de conversa no mesmo pipeline do Assist. Para conferir também comandos simples no histórico da integração, desative **Preferir tratar comandos localmente** nesse pipeline de teste.
3. No painel **OpenAI Personalizado**, selecione a configuração de **Transcrição** e, em **Modelos → Vozes cadastradas**, informe o nome, grave manualmente até 8 segundos e confira a amostra antes de cadastrar. Grave outras amostras com o mesmo nome para melhorar o reconhecimento.
4. Para usar um pedido do Assist como amostra, ative o histórico do agente e a opção **Permitir cadastro de voz pelo histórico**. Após um novo pedido falado, atualize a aba **Histórico**, abra o pedido e clique em **Usar áudio deste pedido para cadastrar voz**. O áudio restante depois dos primeiros 0,5 segundo fica inteiro na memória por até 10 minutos. Pedidos que excedem o limite de áudio do identificador ficam sem amostra. O add-on guarda as amostras que você cadastrar.
5. Para conferir o reconhecimento, pergunte ao Assist **“Quem eu sou?”** pelo mesmo pipeline. O modelo recebe o resultado do pedido atual e os resultados recentes da mesma conversa, em ordem. Assim, ele pode explicar de quem era a voz reconhecida antes e informar quando a voz do pedido atual ficou desconhecida.

Em **Vozes cadastradas**, abra o nome da pessoa e clique em **Ouvir** para reproduzir as novas gravações. O painel guarda até 40 gravações recentes em armazenamento privado. Remover esse áudio no painel libera a cópia de reprodução e mantém a amostra cadastrada no identificador. As amostras antigas continuam disponíveis para reconhecimento.

Para listar e ouvir as gravações diretamente do Assist Speaker ID, o serviço precisa oferecer os endpoints de leitura de amostras. A extensão [recordings.patch](compat/assist-speaker-id/recordings.patch) foi preparada para o código upstream `fedbed51c61b8ce275b0dfb2741654a1c622f880` (configuração do add-on 0.4.0). Na árvore do add-on, aplique o patch com `git apply` antes de gerar a imagem. Os endpoints exigem o token já configurado e leem as amostras existentes de `speakers.json` e `recordings/` no volume de dados. A instalação precisa usar o volume com os cadastros que você quer consultar. Um add-on instalado com outro slug recebe um volume próprio.

Para reconhecer a voz, o serviço recebe até dois segundos de áudio após os primeiros 0,5 segundo do pedido, em paralelo à transcrição completa. O texto segue assim que a transcrição termina. Se o resultado ainda estiver pendente, a voz fica como desconhecida. A identificação acompanha apenas a solicitação atual e o nome pode personalizar a conversa. As amostras cadastradas ficam no serviço de identificação.

## Áudio com ElevenLabs

1. Na entrada **OpenAI Personalizado**, abra **Reconfigurar** e informe a **Chave de API da ElevenLabs**. A chave também pode ser informada ao instalar a integração. Se a URL da OpenAI continuar a mesma, o campo da chave principal pode ficar vazio para manter o valor salvo.
2. Adicione ou reconfigure um serviço de **Conversão de fala em texto** e selecione **ElevenLabs**. O modelo sugerido é `scribe_v3`. [API de transcrição](https://elevenlabs.io/docs/api-reference/speech-to-text/convert)
3. Para **Conversão de texto em fala**, selecione **ElevenLabs**, escolha um modelo de síntese e informe o ID de uma voz da sua conta. Escolha `eleven_flash_v2_5` para respostas rápidas ou `eleven_v4` para uma fala mais expressiva. [Modelos da ElevenLabs](https://elevenlabs.io/docs/overview/models)
4. Em **Configurações → Assistentes de voz**, selecione os serviços de transcrição e síntese que deseja usar no Assist. Você pode usar os provedores de forma independente.

Use uma chave da ElevenLabs com permissão para as funções escolhidas. A API verifica a chave quando o serviço de áudio é usado.

## Escolher um modelo de áudio

Ao adicionar ou reconfigurar um serviço de transcrição ou síntese de voz, escolha o provedor e selecione um dos modelos da lista. Para usar outro modelo compatível com a API do provedor, escolha **Outro** e informe o ID exato.

Para transcrever com a OpenAI, o modelo sugerido é `gpt-transcribe`. Na OpenAI e na ElevenLabs, o campo **Idioma da transcrição** permite seguir o idioma do Assist, detectar o idioma automaticamente ou escolher um idioma preferido, como português do Brasil. O idioma do Assist continua definindo como os comandos são interpretados. [Guia de transcrição da OpenAI](https://developers.openai.com/api/docs/guides/transcription)

Para falar em dois idiomas no mesmo assistente, use `gpt-transcribe` (OpenAI) ou `scribe_v3` (ElevenLabs). Em **Idioma da transcrição**, selecione **Escolher idioma** e defina, por exemplo, **Português (Brasil)** como idioma preferido e **Inglês** como idioma secundário.

### Ler em voz alta com a OpenAI

Em **Conversão de texto em fala**, escolha **OpenAI → GPT-Realtime 2.1 Mini**. A integração usa o Realtime para ler o texto que o Assist já gerou. A sessão recebe o texto e devolve áudio, sem microfone ou ferramentas. Em instalações com URL de API personalizada, o provedor precisa oferecer o endpoint WebSocket compatível com Realtime.

Use **Instruções de leitura** para orientar pronúncia, pausas e sotaque. Por exemplo:

```text
Leia em português do Brasil. Use o formato de 24 horas. Leia 07:05 como “sete e cinco”, 18:00 como “dezoito horas” e 18:30 como “dezoito e trinta”. Em endereços IP, leia cada número separado pela palavra “ponto”.
```

Selecione a voz no assistente de voz. Os modelos Realtime aceitam velocidade de 0,25 a 1,5 e seguem as instruções como orientações de pronúncia. A OpenAI anunciou o encerramento de GPT-4o mini TTS, TTS-1 e TTS-1 HD em 6 de janeiro de 2027. [Guia de síntese da OpenAI](https://developers.openai.com/api/docs/guides/text-to-speech)

### Reprodução por streaming no Assist

O OpenAI Personalizado entrega áudio ao Assist em trechos durante a síntese com GPT-Realtime, OpenAI TTS, ElevenLabs e DeepSeek. Conexões compatíveis com a API da OpenAI precisam oferecer saída de áudio PCM no endpoint de síntese. Em dispositivos TECHO5, a opção **Reply delivery → Streamed** reproduz o áudio conforme ele chega depois que o agente termina de gerar o texto. Com **Early**, o Assist pode começar a falar enquanto um agente compatível ainda escreve a resposta. A síntese aguarda uma frase ou um parágrafo inicial e lê o restante quando estiver disponível. Respostas curtas podem sair de uma vez. [Modos do TECHO5](https://github.com/HuskerMinion/techo5/blob/main/docs/setup.md#two-wake-words-two-assistants) · [Streaming no Assist](https://contributors.home-assistant.io/core/entities/tts/)

### Prompt do Realtime do Echo no Home Assistant

O **Relay Realtime** permite editar no Home Assistant as instruções de uma sessão de voz do TECHO5 com a OpenAI. O Echo envia o áudio pelo relay e continua chamando as ferramentas do Home Assistant pelo MCP configurado no aparelho.

1. Em **Configurações → Dispositivos e serviços → OpenAI Personalizado**, adicione um **Relay Realtime** na conta com o endpoint oficial da OpenAI. Gere uma chave aleatória para o relay, com 32 a 256 caracteres ASCII sem espaços. Guarde-a para usar no Echo.
2. Selecione o dispositivo do Echo e salve as **Instruções gerais**. As regras por cômodo usam a área atual desse dispositivo. As regras por dispositivo são aplicadas depois das do cômodo.
3. Abra **Reconfigurar** no relay criado para obter o caminho do endpoint. Na página do Echo, em **Voice → Realtime voice**, selecione **OpenAI** e informe em **Relay** o endereço HTTPS do Home Assistant com o esquema `wss://`, seguido desse caminho. O endereço precisa ser acessível a partir do Echo e usar um certificado aceito pelo aparelho. Se houver proxy reverso, ele precisa encaminhar o WebSocket e o cabeçalho `Authorization`. [Proxy reverso no Home Assistant](https://www.home-assistant.io/integrations/http/#reverse-proxies)
4. No campo de chave do provedor, cole a chave do relay. Selecione o modelo e a palavra de ativação no Echo e salve. A integração usa a chave OpenAI da conta para conectar à API.

Ao abrir uma nova sessão, o relay acrescenta as instruções gerais e as do cômodo e do dispositivo às instruções que o Echo envia. Se você já copiou seu prompt para o Echo, pode mover esse texto para o relay. O campo geral aceita Jinja, incluindo `states('input_text.prompt_extra_chatgpt')` e `llm_context.device_id`. Para atualizar o prompt, edite o relay no Home Assistant e inicie uma nova sessão de voz. [Configuração Realtime do TECHO5](https://github.com/HuskerMinion/techo5/blob/main/docs/setup.md#realtime-voice)

Em **Verbosidade da resposta**, escolha **Curta**, **Equilibrada** ou **Detalhada** para definir o tamanho padrão da fala. **Seguir as instruções** usa o tamanho indicado no prompt. As regras por cômodo e dispositivo podem pedir outro nível de detalhe.

Ative **Carregar entidades do Assist no início da sessão** para enviar à OpenAI os IDs, nomes, apelidos e estados das entidades expostas ao Assist, agrupadas por cômodo. Estados, opções de seletores e atributos refletem o início da sessão. O inventário tem um limite de 400.000 bytes, cerca de 100 mil tokens na estimativa de quatro bytes por token. As opções e os atributos ocupam o espaço disponível após os dados básicos. Se os dados básicos excederem o limite, a sessão abre com consulta sob demanda pelo MCP.

O formulário do relay mostra a **Estimativa de tokens iniciais**, antes do áudio. Ela separa as instruções do relay, o inventário do Assist e, depois que o Echo abrir uma sessão pelo relay, o prompt e os esquemas das ferramentas enviados pelo aparelho. A estimativa usa um token para cada quatro caracteres de texto e soma os valores disponíveis. Para recalcular com os campos preenchidos sem salvar, marque **Atualizar estimativa de tokens** e envie o formulário.

Em **Configurações da sessão**, você pode escolher o modelo e a voz de cada Echo, informar a velocidade de fala de 0,25× a 1,5×, ajustar o esforço em modelos com raciocínio e usar redução de ruído para microfone próximo ou distante. Os campos com **Usar configuração do Echo** seguem a escolha do aparelho. **Padrão do provedor** usa o esforço padrão do modelo.

Na mesma seção, escolha o modelo e o idioma da transcrição para melhorar o texto que o Echo registra em **Last heard**. Com **GPT-Transcribe** ou **GPT-Live-Transcribe**, escreva um nome ou termo por linha para orientar a transcrição. Os ajustes entram na próxima sessão Realtime. [Parâmetros da sessão](https://developers.openai.com/api/reference/resources/realtime/client-events/)

## Código de origem

Esta versão deriva da [integração oficial OpenAI no Home Assistant Core 2026.11.3](https://github.com/home-assistant/core/tree/92da9f154079459b9e547126f9bd9fce726de16a/homeassistant/components/openai_conversation). A pasta `translations` inclui textos em inglês e português do Brasil.

Código distribuído sob a [licença Apache 2.0](LICENSE.md).
