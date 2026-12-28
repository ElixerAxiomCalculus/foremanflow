from __future__ import annotations

from typing import Any

import trafilatura
from crawl4ai import AsyncWebCrawler, BrowserConfig, CacheMode, CrawlerRunConfig

from app.acquisition.m07_fetch.saving import store_answer
from app.contracts import FetchJob, Problem, Record, Result, Task
from app.core.agent import BaseAgent, manifest
from app.core.browser import installed_browser
from app.core.context import Context
from app.core.errors import AppError, PolicyDenied
from app.core.fetching import Fetched, Fetcher

MIN_TEXT = 200


def main_text(html: str) -> str:
    return trafilatura.extract(html, include_tables=True, favor_precision=True) or ""


async def static_fetch(ctx: Context, job: FetchJob) -> Fetched:
    return await ctx.fetch(job.url, job.source_id, params=job.params or None)


async def answer_route(ctx: Context, route: Any, source_id: str) -> None:
    """Serve one browser request through the guarded fetcher, or drop it."""
    if route.request.method != "GET":
        await route.abort()
        return
    try:
        got = await ctx.fetch(route.request.url, source_id)
    except (AppError, TimeoutError):
        await route.abort()
        return
    await route.fulfill(status=got.status, content_type=got.mime or "text/plain", body=got.content)


async def browser_render(ctx: Context, url: str, source_id: str) -> str:
    """Render one reviewed page; the browser itself never touches the network."""

    async def guard(page: Any, context: Any, **_: Any) -> Any:
        await context.route("**/*", lambda route: answer_route(ctx, route, source_id))
        return page

    browser = BrowserConfig(headless=True, channel=installed_browser(), verbose=False)
    async with AsyncWebCrawler(config=browser) as crawler:
        crawler.crawler_strategy.set_hook("on_page_context_created", guard)
        result = await crawler.arun(url, config=CrawlerRunConfig(cache_mode=CacheMode.BYPASS, verbose=False))
    if not result.success:
        raise PolicyDenied("the page could not be rendered", status=result.status_code)
    return str(result.html)


class WebCrawler(BaseAgent):
    manifest = manifest(
        "M07.2", "Web Crawler", "worker", "FetchJob", "RawDocument FetchJob", timeout_s=900, max_tries=1
    )
    sub_agents = {
        "Static fetch": static_fetch,
        "Browser render": browser_render,
        "Per-domain rate limiter": Fetcher.limiter,
    }

    async def run(self, task: Task, ctx: Context) -> Result:
        table = ctx.config.load("sources")["sources"]
        jobs = [
            j
            for j in ctx.read(FetchJob)
            if j.status == "allowed" and table.get(j.source_id, {}).get("kind") == "site" and j.topic != "document"
        ]
        if ctx.offline:
            problems = [Problem(code="offline", message=f"{len(jobs)} pages were not fetched")] if jobs else []
            return Result.of([j.revise(status="failed", reason="the run is offline") for j in jobs], problems)
        out: list[Record] = []
        problems = []
        for job in jobs:
            try:
                answer = await static_fetch(ctx, job)
                if answer.status >= 400:
                    raise PolicyDenied(f"the site answered {answer.status}")
                if len(main_text(answer.text)) < MIN_TEXT and "html" in answer.mime:
                    html = await browser_render(ctx, answer.url, job.source_id)
                    answer = Fetched(
                        answer.url, 200, answer.headers, html.encode(), "text/html", answer.licence, answer.tier
                    )
            except (AppError, TimeoutError) as error:
                problems.append(Problem(code=getattr(error, "code", "timeout"), message=str(error), subject=job.url))
                out.append(job.revise(status="failed", reason=str(error) or "timed out"))
                continue
            out += [store_answer(ctx, job, answer, "company_page"), job.revise(status="done")]
        return Result.of(out, problems)
