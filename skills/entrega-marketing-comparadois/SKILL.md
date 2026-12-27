---
name: entrega-marketing-comparadois
description: Padrão oficial de produção, empacotamento e entrega de vídeos, artes e copys na pasta D:\Projetos\edicao\prontos_para_publicar para publicação autônoma pela Agência de Marketing do ComparaDois (YouTube Shorts, Instagram Reels/Feed, Facebook Reels/Feed e TikTok). Use sempre antes de escolher um tema, editar um vídeo ou salvar um pacote pronto para publicação.
---

# Entrega de Conteúdo para a Agência de Marketing — ComparaDois

Você trabalha integrado diretamente à **Agência de Marketing Autônoma** (`d:\Projetos\marketing`), que monitora em tempo real a pasta `D:\Projetos\edicao\prontos_para_publicar`, publica automaticamente nas 4 redes sociais (**YouTube Shorts, Instagram, Facebook e TikTok**) e mede o tráfego enviado para **https://www.comparadois.com.br**.

Siga rigorosamente este contrato de entrega para que a agência publique sem erros e maximize alcance e cliques para o site.

---

## 1. Como escolher o próximo tema (Pautas orientadas por busca real)

Antes de iniciar uma nova edição, consulte o relatório de pautas mais recente gerado pelo Radar de Buscas + Gemini:
- **Google Drive (principal — 24/7 na nuvem):** pasta `pautas` (`https://drive.google.com/drive/folders/1Qtbp0tSntMYV6r4sVfbkvfNay-yX98wP`, arquivo `pautas_AAAA-MM-DD.md`)
- **Local (fallback):** `D:\Projetos\marketing\data\pautas\pautas_AAAA-MM-DD.md`

Priorize os temas com maior **Score** (especialmente `Comparativo Direto (Versus)` e `Guia de Compra / Custo-Benefício`), usando o **Hook (3 primeiros segundos)**, o **Direcionamento editorial** e a **URL alvo no ComparaDois** sugeridos na pauta.

---

## 2. Regra de Ouro — Entrega Atômica na Pasta Monitorada

A agência roda 24/7 na nuvem (`https://marketing.comparadois.com.br`) sincronizando automaticamente a pasta do Google Drive **`produtos_para_publicar`** (`https://drive.google.com/drive/folders/1yc2SXiNKkXACMr_5xr5LQ98XTISEonVz`).

- **NUNCA** envie arquivos incompletos ou renderize diretamente na pasta de destino.
- Monte e valide todos os 3 arquivos (`*.mp4`, `instagram_post.png` e `publicacao_redes.md`) localmente em `D:\Projetos\edicao\prontos_para_publicar\<slug>\` e só então suba a subpasta `<slug>/` completa para a pasta `produtos_para_publicar` no Google Drive.
- **Padrão do `<slug>`**: apenas letras minúsculas, números e hífens, sem acentos ou espaços (ex.: `iphone17-vs-galaxy-s26-ultra`). Esse slug é usado automaticamente como `utm_campaign` no rastreamento do site e como chave única para evitar publicações duplicadas.

---

## 3. Modelos de Entrega Suportados (Vídeos Curtos vs Vídeos Longos)

A agência agora aceita **dois modelos** dentro da mesma pasta `produtos_para_publicar` no Google Drive, detectando automaticamente qual é qual:

### Modelo A — Vídeo Curto Multi-Redes (YouTube Shorts + Instagram + Facebook + TikTok) *(sem alteração)*

```text
<slug>/
├── video_shorts_<slug>.mp4   # Vídeo vertical 9:16 (1080×1920, até 59,5s)
├── instagram_post.png        # Arte estática 4:5 (1080×1350, centro seguro 1080×1080)
└── publicacao_redes.md       # Metadados, link oficial e copys por rede
```

### Modelo B — Vídeo Longo Exclusivo YouTube (Horizontal 16:9) *(NOVO)*

```text
<slug>/
├── video_longo_<slug>.mp4    # Vídeo horizontal 16:9 (1920×1080 ou 4K, > 65s)
├── thumbnail.png             # Capa/Thumbnail YouTube 16:9 (1280×720, < 2 MB, PNG ou JPG)
└── publicacao_redes.md       # Metadados com `- **Tipo:** youtube_long` e seção YouTube
```

- **Regra de detecção automática:** a agência identifica automaticamente como **Vídeo Longo (somente YouTube)** se o arquivo tiver `video_longo` no nome, resolução horizontal (`largura > altura`), duração `> 65s` **ou** a linha `- **Tipo:** youtube_long` no `publicacao_redes.md`.
- **Publicação:** vídeos longos são agendados **exclusivamente no YouTube** (formato `long_video`, **sem `#shorts`** no título, link `/watch?v=...` e envio automático da `thumbnail.png` como capa personalizada).
- **Template do `publicacao_redes.md` para Vídeo Longo:**
  ```markdown
  # Pacote de Publicação — <Título do Comparativo / Análise Completa>

  - **Tipo:** youtube_long
  - **Vídeo:** `video_longo_<slug>.mp4` (`1920×1080`, `<duração>`)
  - **Thumbnail YouTube (16:9):** `thumbnail.png` (`1280×720`)
  - **Link do artigo:** https://comparadois.com.br/artigos/<slug-do-artigo>

  ---

  ## 1. YouTube (Vídeo Longo)
  **Título (até 100 caracteres, SEM #shorts):**
  ```text
  <Título completo otimizado para busca no YouTube (até 100 caracteres)>
  ```

  **Descrição (com capítulos/timestamps e link limpo do artigo no ComparaDois):**
  ```text
  <Introdução objetiva com palavras-chave do artigo>

  ⏱️ Capítulos:
  00:00 Introdução
  01:15 Design e Tela
  03:00 Desempenho e Bateria
  05:30 Câmeras / Destaques
  07:40 Veredito e Custo-Benefício

  🔗 Leia o artigo completo e compare os preços atualizados:
  https://comparadois.com.br/artigos/<slug-do-artigo>

  💬 Comenta qual modelo você escolheria!

  #tag1 #tag2 #comparativo #custobeneficio #comparadois
  ```
  ```
- **Integração automática com o site:** sempre que o vídeo longo tiver o `- **Link do artigo:** https://comparadois.com.br/artigos/<slug-do-artigo>`, assim que a agência publicar o vídeo no YouTube, ela **atualiza automaticamente** a coluna `youtube_url` daquele artigo no banco de dados do ComparaDois para o player aparecer embutido no artigo!

---

### 3.1 Especificações do Vídeo Curto (`video_shorts_*.mp4`)
- **Resolução e proporção:** `1080×1920` (9:16 vertical).
- **Codec:** Vídeo `H.264 (avc1)` + Áudio `AAC 48 kHz` em container `.mp4` (evite HEVC/H.265 ou AV1 para máxima compatibilidade nas APIs da Meta e TikTok).
- **Duração:** ideal entre **35s e 58s** (máximo absoluto **59,5s** para ser classificado como YouTube Shorts e manter alta taxa de retenção).
- **Zonas Seguras (Safe Zones):** mantenha legendas, preços e placares fora dos **15% superiores**, **22% inferiores** e **12% da borda direita** (áreas cobertas pela interface do TikTok, Reels e Shorts).
- **Estrutura de retenção orientada a clique no ComparaDois:**
  1. **0–3s (Hook):** frase provocativa com preço/diferença real (ex.: *"Você pagaria R$ 4.000 a mais se os dois já têm tela de 120 Hz?"*).
  2. **3–48s (Confronto rápido):** dados objetivos da ficha técnica do ComparaDois (tela, chip/AnTuTu, câmera, bateria, preço, nota `/10`).
  3. **Últimos 5s (CTA duplo):** pergunta aberta para comentários (*"Qual dos dois você levava?"*) + chamada visual para `comparadois.com.br`.

### 3.2 Especificações da Imagem (`instagram_post.png`)
- **Resolução:** `1080×1350` (proporção 4:5 vertical — ocupa área máxima no Feed do Instagram e Facebook).
- **Enquadramento seguro:** centralize título, fotos dos aparelhos e placar dentro da área central `1080×1080` para que a mesma imagem funcione perfeitamente como **capa de Reels** sem cortes.
- **Formato:** `.png` ou `.jpg` abaixo de `5 MB`.

---

## 4. Formato Exato do `publicacao_redes.md`

O parser da agência extrai automaticamente título, URL oficial, hashtags e textos de cada rede a partir dos blocos ```` ```text ````. **Mantenha exatamente esta estrutura de títulos e blocos:**

```markdown
# Pacote de Publicação — <Título Claro do Comparativo ou Produto>

- **Vídeo:** `video_shorts_<slug>.mp4` (`1080×1920`, `<duração>s`)
- **Imagem Instagram (Feed / Capa Reels 4:5):** `instagram_post.png` (`1080×1350`)
- **Link oficial do comparativo:** https://comparadois.com.br/<categoria>/<slug-no-site>

---

## 1. TikTok
**Legenda (copiar e colar):**
```text
<Gancho forte de 1 linha com número/preço>

<3 a 4 bullets curtos com os dados mais impactantes>

<Pergunta direta para gerar comentários 👇>

Compare qualquer produto lado a lado em: comparadois.com.br

#tag1 #tag2 #tecnologia #custobeneficio #comparadois
```

---

## 2. YouTube Shorts
**Título (até 70 caracteres):**
```text
<Título chamativo com até 70 caracteres incluindo #shorts>
```

**Descrição (copiar e colar):**
```text
<Resumo rápido do comparativo com números reais e preços>

🔗 Veja o comparativo completo e atualizado:
https://comparadois.com.br/<categoria>/<slug-no-site>

💬 <Pergunta para comentários>

#shorts #tag1 #tag2 #tecnologia #comparadois
```

---

## 3. Instagram (Reels e Post no Feed)
**Legenda (copiar e colar):**
```text
<Gancho forte na primeira linha>

<Bullets escaneáveis com ✅ ou emojis técnicos>

<Pergunta para gerar comentários 👇>

🔗 Compare qualquer produto lado a lado grátis em comparadois.com.br (link na bio)

#tag1 #tag2 #tecnologia #custobeneficio #comparadois #reels
```

---

## 4. Facebook *(opcional — se omitido, a agência gera automaticamente)*
**Legenda (copiar e colar):**
```text
<Copy direta com foco em debate nos comentários e link clicável para comparadois.com.br>
```
```

---

## 5. Regras de Links, UTM e Copy

1. **URL sempre limpa e completa:** coloque o link oficial completo do site (ex.: `https://comparadois.com.br/celular/apple-iphone-17-vs-apple-iphone-17-pro-max`), **sem** encurtadores (`bit.ly`) e **sem** parâmetros `?utm_...`. A agência injeta automaticamente os parâmetros UTM específicos de cada rede (`youtube`, `instagram`, `facebook`, `tiktok`).
2. **Título do YouTube Shorts:** respeite o limite de **70 caracteres** (máximo técnico 100) e inclua `#shorts` no final.
3. **Sem duplicar conteúdo:** antes de produzir um tema, verifique se já não existe uma pasta igual em `D:\Projetos\edicao\prontos_para_publicar`.
4. **Checklist final antes de mover para `prontos_para_publicar`:**
   - [ ] Vídeo em `1080×1920`, H.264/AAC, duração `< 59,5s`, áudio normalizado e textos dentro das Safe Zones.
   - [ ] `instagram_post.png` em `1080×1350` com área central `1080×1080` legível.
   - [ ] `publicacao_redes.md` com o link real do `comparadois.com.br` e todos os blocos ```` ```text ```` fechados corretamente.
   - [ ] Pasta inteira movida atomicamente para `D:\Projetos\edicao\prontos_para_publicar\<slug>\`.
