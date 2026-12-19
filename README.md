# Agência de Marketing Autônoma — Comparadois (`www.comparadois.com.br`)

Sistema autônomo de operação de marketing digital construído sob medida para o **Comparadois**.
Monitora continuamente a pasta `D:\Projetos\edicao\prontos_para_publicar`, distribui conteúdos nas 4 redes sociais (**YouTube Shorts, Instagram Reels/Feed, Facebook Reels/Feed e TikTok**) com links UTM rastreáveis para `www.comparadois.com.br`, e executa um **Radar de Tendências e Demanda do Brasil** para direcionar automaticamente as próximas pautas de vídeo.

---

## Como funciona o fluxo autônomo

1. **Watcher em tempo real (`src/watcher/`)**:
   - Monitora `D:\Projetos\edicao\prontos_para_publicar` (sem alterar nem apagar seus arquivos originais).
   - Lê automaticamente `publicacao_redes.md`, `*.mp4` (extraindo duração e resolução via `ffprobe`) e `instagram_post.png`.
   - Injeta parâmetros **UTM** (`utm_source`, `utm_medium=social`, `utm_campaign=<slug>`) nos links do `comparadois.com.br` e gera automaticamente a copy otimizada para o **Facebook** com link clicável.
   - Agenda cada rede nos horários de pico do Brasil (`12:00`, `18:30`, `20:30`).

2. **Publicadores Oficiais (`src/publishers/`)**:
   - **YouTube Shorts**: YouTube Data API v3 (OAuth 2.0 + upload resumável).
   - **Instagram Reels & Feed**: Meta Graph API (com endpoint `/media-bridge/` embutido para servir arquivos locais via Cloudflare Tunnel/ngrok).
   - **Facebook Reels & Feed**: Meta Graph API (upload direto em 3 etapas para Reels e multipart para Fotos, sem precisar de URL pública).
   - **TikTok**: TikTok Content Posting API v2 (suporta modo `inbox` para rascunhos imediatos ou `direct` para publicação direta).

3. **Radar de Buscas & Diretor Editorial (`src/intelligence/`)**:
   - Coleta buscas reais no Brasil via **Google Autocomplete BR** (`X vs Y`, `melhor celular custo benefício`, etc.), **Google Trends BR RSS** e **Google News Tecnologia BR**.
   - Pontua cada busca por intenção comercial/comparativa e gera pautas prontas em `data/pautas/pautas_AAAA-MM-DD.md` (com hook de 3 segundos, ângulo, URL alvo e hashtags).
   - Se `GEMINI_API_KEY` estiver configurada no `.env`, usa o Gemini para refinar os ganchos virais.

4. **Painel de Controle Web & Relatórios (`src/dashboard/` e `src/analytics/`)**:
   - Interface web em `http://127.0.0.1:8088` com fila de publicação, botões de disparo manual/simulação, radar de pautas e logs em tempo real.
   - Relatório diário automático em `data/reports/relatorio_AAAA-MM-DD.md`.

---

## Comandos Principais

Sempre usando o ambiente virtual `.venv`:

```powershell
# 1. Iniciar a agência completa 24/7 (Watcher + Agendador + Radar + Painel Web)
.\.venv\Scripts\python.exe agency.py start

# 2. Ver status das integrações e filas
.\.venv\Scripts\python.exe agency.py status

# 3. Escanear a pasta prontos_para_publicar manualmente
.\.venv\Scripts\python.exe agency.py scan

# 4. Rodar o Radar de Tendências e gerar pautas agora
.\.venv\Scripts\python.exe agency.py radar

# 5. Simular publicação de todos os itens pendentes (modo seguro DRY_RUN)
.\.venv\Scripts\python.exe agency.py publish --dry-run --all

# 6. Autenticar YouTube (após salvar credentials/youtube_client_secret.json)
.\.venv\Scripts\python.exe agency.py auth-youtube

# 7. Gerar relatório executivo diário
.\.venv\Scripts\python.exe agency.py report
```

---

## Ativando Publicações Reais (Passo a Passo das APIs)

Por segurança, o projeto começa com `DRY_RUN=true` no arquivo `.env`. Para publicar de verdade:

1. **YouTube**: No Google Cloud Console, ative a *YouTube Data API v3*, crie credenciais OAuth 2.0 (*Desktop App*), salve o JSON em `credentials/youtube_client_secret.json` e execute `.\.venv\Scripts\python.exe agency.py auth-youtube`.
2. **Facebook & Instagram (Meta)**: Em [developers.facebook.com](https://developers.facebook.com), crie um app tipo Business, gere o token de página e conta Instagram Business (`instagram_content_publish`, `pages_manage_posts`) e preencha no `.env`. Para Instagram, exponha o `/media-bridge` via `cloudflared tunnel --url http://127.0.0.1:8088` e coloque a URL HTTPS em `PUBLIC_MEDIA_BASE_URL=https://seu-tunel.trycloudflare.com/media-bridge`.
3. **TikTok**: Em [developers.tiktok.com](https://developers.tiktok.com), ative a *Content Posting API* e preencha `TIKTOK_ACCESS_TOKEN` no `.env` (`TIKTOK_POST_MODE=inbox` funciona imediatamente sem aguardar auditoria).
4. **Ativar produção**: Altere `DRY_RUN=false` no `.env` e reinicie `agency.py start`.
5. **Inicialização automática no Windows (opcional)**: Execute `powershell -ExecutionPolicy Bypass -File .\scripts\install_windows_task.ps1`.
