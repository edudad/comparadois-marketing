from __future__ import annotations

import typer
import uvicorn
from rich.console import Console
from rich.table import Table

from src.analytics.reporter import generate_daily_report
from src.config import settings
from src.database import db
from src.intelligence.director import generate_editorial_briefs
from src.publishers.dispatcher import dispatch_due_publications, dispatch_publication
from src.publishers.tiktok import TikTokPublisher
from src.publishers.youtube import YouTubePublisher
from src.scheduler.calendar import rebalance_schedule
from src.watcher.gdrive_sync import gdrive_sync
from src.watcher.scanner import scan_watch_directory

app = typer.Typer(
    name="agency",
    help="Agência de Marketing Autônoma — Comparadois (www.comparadois.com.br)",
    no_args_is_help=True,
)
console = Console()


@app.command()
def start(
    host: str = typer.Option(settings.dashboard_host, help="Host do painel web"),
    port: int = typer.Option(settings.dashboard_port, help="Porta do painel web"),
) -> None:
    """Inicia a agência autônoma 24/7 (watcher + agendador + radar + painel web)."""
    console.print(f"[bold cyan]Iniciando {settings.agency_name}[/bold cyan]")
    console.print(f"Pasta monitorada: [green]{settings.content_watch_dir}[/green]")
    console.print(f"Painel web: [bold underline]http://{host}:{port}[/bold underline]")
    console.print(f"Modo DRY_RUN: [yellow]{settings.dry_run}[/yellow]")
    uvicorn.run("src.dashboard.app:app", host=host, port=port, reload=False)


@app.command()
def scan() -> None:
    """Escaneia D:\\Projetos\\edicao\\prontos_para_publicar e enfileira novos conteúdos."""
    res = scan_watch_directory()
    console.print(
        f"[green]Varredura concluída:[/green] {res['scanned']} pacotes encontrados, "
        f"{res['new_packages']} novos, {res['queued_publications']} publicações enfileiradas."
    )
    pkgs = db.list_packages()
    table = Table(title="Pacotes Detectados")
    table.add_column("Slug", style="cyan")
    table.add_column("Título", style="white")
    table.add_column("Vídeo", style="green")
    table.add_column("Publicações", style="magenta")
    for p in pkgs:
        dur = f"{p['video_duration_sec']}s ({p['video_width']}x{p['video_height']})" if p.get("video_duration_sec") else "-"
        pub_summary = ", ".join(f"{x['platform']}:{x['format']}({x['status']})" for x in p["publications"])
        table.add_row(p["slug"], p["title"], dur, pub_summary)
    console.print(table)


@app.command()
def publish(
    dry_run: bool = typer.Option(settings.dry_run, "--dry-run/--live", help="Simula ou publica de verdade"),
    all_pending: bool = typer.Option(False, "--all", help="Publica todos os pendentes ignorando o horário agendado"),
) -> None:
    """Dispara publicações agendadas (ou todas pendentes com --all)."""
    if all_pending:
        due = db.get_due_publications(reference_iso="2999-12-31T23:59:59")
        results = []
        for pub in due:
            r = dispatch_publication(pub["id"], force_dry_run=dry_run)
            results.append(
                {
                    "slug": pub["slug"],
                    "platform": pub["platform"],
                    "format": pub["format"],
                    "success": r.success,
                    "url": r.external_url,
                    "error": r.error,
                }
            )
    else:
        results = dispatch_due_publications(force_dry_run=dry_run)

    if not results:
        console.print("[yellow]Nenhuma publicação pendente para disparo neste momento.[/yellow]")
        return

    table = Table(title=f"Resultado das Publicações ({'DRY-RUN' if dry_run else 'PRODUÇÃO'})")
    table.add_column("Pacote", style="cyan")
    table.add_column("Rede", style="magenta")
    table.add_column("Formato")
    table.add_column("Status")
    table.add_column("URL / Erro")
    for r in results:
        status = "[green]OK[/green]" if r["success"] else "[red]ERRO[/red]"
        detail = r["url"] if r["success"] else (r["error"] or "-")
        table.add_row(r["slug"], r["platform"].upper(), r["format"], status, str(detail))
    console.print(table)


@app.command()
def radar(top: int = typer.Option(10, help="Quantidade de pautas prioritárias a gerar")) -> None:
    """Analisa buscas reais no Brasil (Google/Trends/News) e gera pautas para próximos vídeos."""
    console.print("[cyan]Coletando tendências e intenções de busca no Brasil...[/cyan]")
    res = generate_editorial_briefs(top_n=top, refresh_radar=True)
    console.print(
        f"[green]Pronto![/green] {res['briefs_count']} pautas geradas em: [bold]{res['file_path']}[/bold]"
    )
    table = Table(title="Top Pautas Recomendadas — Comparadois")
    table.add_column("#", style="dim")
    table.add_column("Score", style="yellow")
    table.add_column("Tema / Busca", style="cyan")
    table.add_column("Tipo", style="magenta")
    table.add_column("Hook Sugerido", style="white")
    for idx, b in enumerate(res.get("briefs", []), start=1):
        table.add_row(str(idx), str(b["priority_score"]), b["title"], b["topic_type"], b["hook"])
    console.print(table)


@app.command()
def report() -> None:
    """Coleta métricas das redes e gera o relatório executivo diário."""
    path = generate_daily_report()
    console.print(f"[green]Relatório gerado com sucesso:[/green] {path}")


@app.command()
def status() -> None:
    """Mostra o status completo da agência, filas e credenciais das APIs."""
    stats = db.get_summary_stats()
    creds = settings.platform_credentials_status()

    console.print(f"\n[bold cyan]{settings.agency_name}[/bold cyan] — {settings.site_url}")
    console.print(f"Pasta monitorada: {settings.content_watch_dir}")
    console.print(f"Modo DRY_RUN: [bold yellow]{settings.dry_run}[/bold yellow]\n")

    t1 = Table(title="Credenciais e Integrações")
    t1.add_column("Serviço", style="cyan")
    t1.add_column("Ativo")
    t1.add_column("Configurado")
    t1.add_column("Detalhe")
    for name, info in creds.items():
        t1.add_row(
            name.upper(),
            "[green]Sim[/green]" if info["enabled"] else "[dim]Não[/dim]",
            "[green]OK[/green]" if info["configured"] else "[yellow]Pendente[/yellow]",
            info["detail"],
        )
    console.print(t1)

    console.print(
        f"\nPacotes: [bold]{stats['packages']}[/bold] | "
        f"Agendadas: [cyan]{stats['scheduled_total']}[/cyan] | "
        f"Publicadas: [green]{stats['published_total']}[/green] | "
        f"Simulações: [yellow]{stats['dry_run_total']}[/yellow] | "
        f"Pautas: [magenta]{stats['editorial_briefs']}[/magenta]\n"
    )


@app.command("auth-youtube")
def auth_youtube() -> None:
    """Executa o login OAuth 2.0 do YouTube Data API v3 e salva o token localmente."""
    yt = YouTubePublisher()
    token_path = yt.authenticate_interactive()
    console.print(f"[green]YouTube autenticado com sucesso![/green] Token salvo em: {token_path}")


@app.command("auth-tiktok")
def auth_tiktok(
    callback_url: str = typer.Option("", help="URL de retorno com ?code=... após autorizar no navegador"),
) -> None:
    """Gera o link de login do TikTok ou troca a URL de retorno pelo access_token."""
    tt = TikTokPublisher()
    if not callback_url:
        url = tt.build_auth_url()
        console.print("[cyan]Abra esta URL no navegador para autorizar sua conta TikTok:[/cyan]\n")
        console.print(url)
        console.print("\nDepois de autorizar, copie a URL para onde o navegador redirecionar e rode:")
        console.print('  .\\venv\\Scripts\\python.exe agency.py auth-tiktok --callback-url "URL_COPIADA"')
        return
    data = tt.exchange_code_for_token(callback_url)
    console.print(f"[green]TikTok autenticado com sucesso![/green] Open ID: {data.get('open_id')}")


@app.command("auth-gdrive")
def auth_gdrive() -> None:
    """Autentica o Google Drive via OAuth 2.0 e salva credentials/gdrive_token.json."""
    token_path = gdrive_sync.authenticate_interactive()
    console.print(f"[green]Google Drive autenticado com sucesso![/green] Token salvo em: {token_path}")


@app.command("sync-gdrive")
def sync_gdrive() -> None:
    """Sincroniza pacotes novos da pasta configurada no Google Drive agora."""
    res = gdrive_sync.sync_incoming_packages()
    console.print(
        f"[green]Google Drive sincronizado:[/green] {res['folders_checked']} pastas verificadas, "
        f"{res['files_downloaded']} arquivos baixados."
    )


@app.command()
def rebalance() -> None:
    """Reorganiza dinamicamente a fila semanal (1 vídeo/dia até 7, depois múltiplos horários)."""
    res = rebalance_schedule()
    console.print(
        f"[green]Cronograma rebalanceado:[/green] {res['rebalanced_packages']} pacotes "
        f"({res['updated_publications']} publicações)."
    )
    for a in res["assignments"]:
        console.print(f"  • [cyan]{a['scheduled_at']}[/cyan] — {a['title']} ({a['slug']})")


if __name__ == "__main__":
    app()
