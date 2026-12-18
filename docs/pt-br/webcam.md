# Usando a câmera / webcam USB

**Idiomas: [English](../webcam.md) · [Português (BR)](webcam.md) · [Español](../es/webcam.md) · [简体中文](../zh-Hans/webcam.md)**

O KlipPocket consegue transmitir uma imagem de câmera ao vivo para
monitorar a impressão — a câmera do próprio aparelho, ou uma webcam USB
UVC conectada via OTG/hub.

<p align="center"><img src="../images/camera-octoeverywhere-settings.png" alt="Tela de configurações mostrando a seção Câmera" width="336"></p>

## Ativando

1. **Configurações → Câmera → Ativar servidor de câmera.**
2. **Fonte da câmera** deixa você escolher qual câmera usar:
   - **Automático** (padrão) — prioriza uma webcam USB conectada sobre a
     câmera embutida, e troca ao vivo se você conectar/desconectar uma
     enquanto o servidor está rodando.
   - Ou fixe uma câmera específica. Em aparelhos com várias lentes por
     lado (principal/ultra-wide/telefoto atrás, às vezes duas na frente),
     cada uma aparece listada separadamente com a distância focal
     equivalente a 35mm — ex.: "Câmera traseira 1 (26mm)" vs "Câmera
     traseira 2 (14mm)" — o mesmo número usado na propaganda do seu
     celular, então dá pra diferenciar de verdade.
3. **Rotação da câmera** alterna entre 0°/90°/180°/270°, para um celular
   montado de lado ou de cabeça para baixo.
4. **Stream MJPEG** e **Stream WebRTC** escolhem quais streams a câmera serve
   (veja [Streams: MJPEG e WebRTC](#streams-mjpeg-e-webrtc)). Os dois vêm
   ligados por padrão.

A imagem é servida em `http://<ip-do-aparelho>:8889/` (stream MJPEG),
`http://<ip-do-aparelho>:8889/webrtc` (WebRTC) e
`http://<ip-do-aparelho>:8889/snapshot` (JPEG único); os endereços no estilo webcam
`http://<ip-do-aparelho>:8889/webcam/?action=stream` e
`http://<ip-do-aparelho>:8889/webcam/?action=snapshot` respondem com o mesmo
stream e o mesmo snapshot, para ferramentas que os esperam. Independente da
porta que o Fluidd/Mainsail estejam usando.

### Streams: MJPEG e WebRTC

Além do snapshot, a câmera pode servir dois tipos de vídeo ao vivo:

- **MJPEG** (`/`) é uma sequência de imagens JPEG. Todos os navegadores e
  ferramentas reproduzem, mas usa muita banda e muita CPU do celular, e isso
  cresce com a resolução.
- **WebRTC** (`/webrtc`) é vídeo H.264 enviado por UDP dentro da sua rede local.
  Pesa menos no celular e na rede com a mesma resolução e taxa de quadros,
  principalmente nas resoluções altas. Fluidd e Mainsail reproduzem com o tipo
  de serviço WebRTC do camera-streamer, e o [Dashboard](dashboard.md) reproduz
  sozinho.

Desligue qualquer um em **Configurações → Câmera** (as chaves **Stream MJPEG** e
**Stream WebRTC**; a aba Settings do Dashboard tem as mesmas duas):

| MJPEG | WebRTC | O que acontece |
|---|---|---|
| ligado | ligado | Os dois são servidos (padrão). |
| desligado | ligado | O endereço MJPEG responde "não encontrado" aos outros aparelhos da rede. A aba de pré-visualização do app e o Dashboard continuam recebendo imagem, e o `/snapshot` continua funcionando. |
| ligado | desligado | O endereço `/webrtc` responde "não encontrado". O Dashboard usa MJPEG. |
| desligado | desligado | A câmera não inicia, mesmo com **Ativar servidor de câmera** ligado. |

**Ativar servidor de câmera** continua sendo a chave geral: desligada, nada roda,
seja qual for o valor das outras duas. A aba de pré-visualização do app mostra o
stream MJPEG pela conexão do próprio celular, então continua funcionando com o
MJPEG desligado. Mudar uma chave reinicia o servidor de câmera por um instante.

### Aba de pré-visualização ao vivo

Com o servidor de câmera ativado, uma **aba de câmera** aparece na barra
superior, ao lado de Logs. Ela mostra a transmissão ao vivo — exatamente o
que o Fluidd/Mainsail recebem, com rotação, resolução e zoom — para você
conferir o enquadramento sem abrir o navegador. Na primeira vez o app pede a
**permissão da câmera** (também pedida ao ativar o servidor). Sair da aba
desconecta a pré-visualização, então ela não custa nada quando não usada.
O servidor de câmera segue a chave **Ativar servidor de câmera**, não as impressoras: a pré-visualização funciona mesmo sem nenhuma impressora rodando.

<p align="center"><img src="../images/camera-preview-tab.png" alt="Aba de pré-visualização (zoom 1×) e a mesma visão com zoom 2×" width="288"> <img src="../images/camera-preview-zoom.png" alt="Aba de pré-visualização (zoom 1×) e a mesma visão com zoom 2×" width="288"></p>

### Zoom

**Configurações → Câmera → Zoom da câmera** alterna entre os níveis de zoom
(1×, 1,5×, 2×, 3× … até 10×). Só são oferecidos os níveis que a **câmera
selecionada realmente suporta** — ultra-wide, teleobjetiva e webcam USB têm
limites diferentes — e a lista muda ao trocar a fonte da câmera. Se a câmera
não tiver zoom, a linha mostra "Não suportado". Alterar o zoom reinicia o
servidor de câmera rapidamente.

<p align="center"><img src="../images/camera-settings-zoom.png" alt="Configurações da câmera com a nova linha Zoom da câmera" width="288"></p>

### Toque para focar

Na **aba de pré-visualização da câmera**, toque em qualquer ponto da imagem
para focar naquele local. Um quadrado amarelo mostra onde o foco foi pedido,
se fecha sobre o ponto e desaparece. A lente foca uma vez nessa área e mantém,
e o Fluidd/Mainsail também veem o novo foco, pois recebem o mesmo stream.

<p align="center"><img src="../images/camera-tap-focus.png" alt="Pré-visualização da câmera com o quadrado amarelo de foco após um toque" width="288"></p>

- Funciona em câmeras cujo hardware permite focar em uma área escolhida (a
  maioria das câmeras de celular). Se a câmera selecionada não suporta — muitas
  webcams USB têm foco fixo ou contínuo — a dica abaixo da imagem mostra
  "Esta câmera não suporta foco por toque." e o toque não faz nada, sem
  quebrar nada.
- O toque cai no ponto certo mesmo com **rotação** e **zoom** configurados.
- **O foco é lembrado.** Depois que a lente foca, o app salva o foco, então
  reiniciar o app ou o celular não o perde. Se o foco já está bom, não precisa
  fazer nada.
- Trocar para **outra câmera** esquece o foco salvo (você foca a nova de
  novo). Use **Redefinir foco**, abaixo da pré-visualização, para esquecê-lo
  manualmente — por exemplo, depois de mudar a câmera de lugar.
- Alterar o foco pela configuração de foco manual também substitui o salvo.
- Ao tocar, a câmera passa para o autofoco de um disparo; o modo de foco das
  configurações do app volta a valer na próxima vez que a câmera reiniciar.
- Funciona em aparelhos antigos (Android 5.0+): usa só os controles de foco
  padrão da Camera2 e confere o que a câmera informa antes de se habilitar.

### Flash (luz do celular)

Com uma câmera que tenha flash (em geral a traseira), a **aba da câmera** — no
app e no Dashboard — mostra o botão **Ligar o flash / Desligar o flash** para
iluminar a impressão. O estado é lembrado. Câmeras sem flash (frontal, webcams
USB) mostram "Esta câmera não tem flash.".

Para ligar pelo **Fluidd/Mainsail**, adicione no `moonraker.conf` da impressora
como um dispositivo de energia; ele aparece junto com os demais e pode ser
alternado por lá:

```ini
[power phone_flash]
type: http
on_url: http://127.0.0.1:8889/torch/on
off_url: http://127.0.0.1:8889/torch/off
status_url: http://127.0.0.1:8889/torch/status
response_template:
  {% set resp = http_request.last_response().json() %}
  {resp["state"]}
```

O flash só acende com o servidor de câmera ligado. Os endereços `/torch/on`,
`/torch/off`, `/torch/toggle` e `/torch/status` só respondem ao próprio
celular (o Moonraker da impressora), nunca a outros aparelhos da rede.

#### Macros (opcional)

O G-code não chama HTTP sozinho, mas o Klipper pode pedir ao Moonraker para
mexer em um dispositivo de energia. Acrescente no `printer.cfg` e rode
`RESTART`:

```ini
[gcode_macro FLASH_ON]
gcode:
  {action_call_remote_method("set_device_power", device="phone_flash", state="on")}

[gcode_macro FLASH_OFF]
gcode:
  {action_call_remote_method("set_device_power", device="phone_flash", state="off")}

[gcode_macro FLASH_TOGGLE]
gcode:
  {action_call_remote_method("set_device_power", device="phone_flash", state="toggle")}
```

Elas aparecem como botões no painel de macros do Fluidd/Mainsail, e você pode
chamar `FLASH_ON` no `PRINT_START` e `FLASH_OFF` no `PRINT_END` para iluminar
só durante a impressão. O nome em `device=` precisa ser igual ao da seção
`[power phone_flash]` acima (sem espaços no nome).

Onde o interruptor aparece: no **Fluidd**, no menu de energia da barra
superior; no **Mainsail**, no menu de energia do cabeçalho e no painel
**Power** do dashboard (quando ativado nas configurações da interface). Depois
de editar o `moonraker.conf`, reinicie o Moonraker.

### Suporte a webcam USB

Isso depende do aparelho expor a webcam USB pela API Camera2 padrão do
Android como câmera externa (`LENS_FACING_EXTERNAL`), suportada pela
maioria dos aparelhos baseados em AOSP desde o Android 9, mas que algumas
camadas de câmera de fabricantes não expõem. Em aparelhos cujo HAL de câmera não
implementa o provedor de câmera externa, uma webcam USB UVC pode ser detectada
no nível do sistema/USB, mas não exposta pela Camera2. O app volta para a câmera
embutida sem problemas nesse caso; aparelhos mais próximos do AOSP puro
(algumas TV boxes/tablets Android) têm mais chance de expor a webcam.

## Adicionando no Fluidd ou Mainsail

Fluidd e Mainsail leem a lista de webcams do mesmo lugar — a config de
webcam do próprio Moonraker para aquele perfil — então você só precisa
adicionar **uma vez**, em qualquer um dos dois, e aparece nos dois.

**No Fluidd:** ícone de engrenagem (Configurações) → **Cameras** → **+
Adicionar Camera**:

<p align="center"><img src="../images/fluidd-cameras-settings.png" alt="Seção de configurações de câmeras do Fluidd" width="1280"></p>

| Campo | Valor |
|---|---|
| Nome | qualquer um, ex.: "Webcam USB" |
| Service | `MJPEG-Streamer` |
| Stream URL | `http://<ip-do-aparelho>:8889/` (ou `http://<ip-do-aparelho>:8889/webcam/?action=stream`) |
| Snapshot URL | `http://<ip-do-aparelho>:8889/snapshot` (ou `http://<ip-do-aparelho>:8889/webcam/?action=snapshot`) |

Use `127.0.0.1` só se estiver vendo o Fluidd num navegador no próprio
celular; de outro aparelho, use o IP local do celular (o mesmo que já está
na URL do Fluidd/Mainsail).

<p align="center"><img src="../images/fluidd-dashboard-webcam.png" alt="Painel do Fluidd com a webcam ao vivo" width="1280"></p>

**No Mainsail:** o formulário equivalente fica em **Machine → Webcams**.
Use o tipo de serviço `UV4L-MJPEG` com as mesmas URLs acima. Como a config
é compartilhada, adicionar no Fluidd já basta — aqui está a mesma webcam
já aparecendo ao vivo no dashboard do Mainsail depois de adicionada uma
vez no Fluidd:

<p align="center"><img src="../images/mainsail-dashboard-webcam.png" alt="Painel do Mainsail com a webcam ao vivo" width="1280"></p>

O OctoEverywhere pega essa mesma webcam automaticamente também, assim que
ela estiver configurada aqui — veja [`octoeverywhere.md`](octoeverywhere.md).

### Adicionando a câmera WebRTC

O KlipPocket não adiciona nenhuma câmera à configuração do Moonraker por você,
então a câmera WebRTC é adicionada à mão, como a MJPEG. Ela precisa da chave
**Stream WebRTC** ligada. No Fluidd (**Cameras → + Add Camera**) ou no Mainsail
(**Machine → Webcams**):

| Campo | Valor |
|---|---|
| Name | qualquer um, ex.: "USB Cam WebRTC" |
| Service | `WebRTC (camera-streamer)` |
| Stream URL | `http://<ip-do-aparelho>:8889/webrtc` |
| Snapshot URL | `http://<ip-do-aparelho>:8889/snapshot` |

- **Informe a URL do snapshot completa**, com o IP do celular, não só o
  caminho. O timelapse e o Obico pegam o snapshot da entrada da câmera.
- Mantenha a câmera MJPEG como segunda câmera, ou abra a existente e troque o
  tipo de serviço e as URLs.
- As duas URLs levam o endereço do celular. Dê ao celular um **endereço fixo**
  (uma reserva DHCP no roteador) para que elas não parem de funcionar quando o
  roteador entregar outro. Se o endereço mudar mesmo assim, edite as URLs da
  câmera.

## Solução de problemas

- **O quadro da câmera WebRTC fica preto (Fluidd/Mainsail), ou o Dashboard
  mostra "MJPEG" sob a imagem em vez de "WebRTC":** o WebRTC envia o vídeo por
  UDP entre o celular e o navegador, então confira se os dois estão na mesma
  rede local, se o roteador ou um firewall não bloqueia UDP entre eles e se não
  há VPN ativa no aparelho do navegador. Confira se a chave **Stream WebRTC**
  está ligada. O vídeo é H.264: se o celular não tem codificador H.264 por
  hardware, o WebRTC pode não iniciar e fica o MJPEG. O Dashboard passa sozinho
  para MJPEG depois de alguns segundos sem imagem.
- **A câmera parou de funcionar depois que o endereço do celular mudou:** edite
  as URLs de stream e snapshot da câmera no Fluidd/Mainsail, ou dê ao celular
  um endereço fixo no roteador.
- **O OctoEverywhere não mostra vídeo ao vivo:** ele lê a câmera como MJPEG,
  mesmo quando a câmera no Fluidd/Mainsail é a WebRTC. Ligue a chave
  **Stream MJPEG**.
- **Fluidd/Mainsail rejeita a webcam / mostra erro, mas a URL do stream
  funciona bem numa aba de navegador comum ou `curl`:** isso era um bug
  real (já corrigido) onde `/snapshot` enviava o `Content-Type` errado.
  Confira se está numa build que já inclui a correção — a resposta deve
  ser `Content-Type: image/jpeg`, não `multipart/x-mixed-replace`.
- **Imagem travando ou lenta especificamente ao ver pelo OctoEverywhere
  (mas normal localmente):** a resolução/qualidade/taxa de quadros padrão
  já são ajustadas para isso (medido ~117KB/s a 640x480/~14fps, contra
  ~1,25MB/s no antigo padrão 720p) — uma conexão retransmitida pela nuvem
  é bem mais limitada em banda do que sua rede local. Se ainda estiver
  lento demais para a sua conexão, ou você quiser mais qualidade, o limite
  de FPS e a resolução podem ser ajustados (`CameraService`/
  `Prefs.cameraWidth`/`cameraHeight` no código-fonte) — ainda sem controle
  na interface para isso.
