"""The site's HTML shell: Tailwind from its CDN (no build step), an app shell with a sidebar, and the playground's demo
notice in the playground build. `body` is HTML the caller has already escaped."""

import html

from django.conf import settings

NOTICE = (
    '<div role="note" class="border-b border-amber-300 bg-amber-100 px-4 py-2 text-center text-sm text-amber-900">'
    "<strong>Demo site with made-up data and planted weaknesses. Enter nothing real.</strong></div>"
)

NAV = (("/", "Tasks"), ("/api/tasks", "API"), ("/health", "Status"))


def page(title: str, body: str, *, active: str = "") -> str:
    links = "".join(
        f'<a href="{href}" class="flex items-center rounded-lg px-3 py-2 text-sm font-medium '
        + ("bg-indigo-50 text-indigo-700" if href == active else "text-slate-600 hover:bg-slate-100 hover:text-slate-900")
        + f'">{label}</a>'
        for href, label in NAV
    )
    notice = NOTICE if settings.PLAYGROUND_BUILD else ""
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{html.escape(title if title == "Tasks" else f"{title} · Tasks")}</title>
<script src="https://cdn.tailwindcss.com"></script>
</head>
<body class="min-h-screen bg-slate-50 text-slate-900 antialiased">
{notice}
<header class="flex items-center justify-between border-b border-slate-200 bg-white px-6 py-3">
<a href="/" class="flex items-center gap-2 font-semibold"><span class="grid h-8 w-8 place-items-center rounded-lg bg-indigo-600 text-white">T</span>Tasks</a>
<nav class="flex gap-4 text-sm text-slate-500"><a class="hover:text-slate-900" href="/">Board</a><a class="hover:text-slate-900" href="/api/apx">Account</a></nav>
</header>
<div class="flex">
<aside class="hidden min-h-[calc(100vh-57px)] w-56 shrink-0 border-r border-slate-200 bg-white p-4 md:block">
<p class="mb-2 px-3 text-xs font-semibold uppercase tracking-wider text-slate-400">Workspace</p>
<nav class="space-y-1">{links}</nav>
</aside>
<main class="flex-1 p-8">
<h1 class="mb-6 text-2xl font-bold tracking-tight">{html.escape(title)}</h1>
{body}
</main>
</div>
</body>
</html>
"""


def table(headers: tuple[str, ...], rows: list[tuple]) -> str:
    """Rows as a styled table, every cell escaped."""
    head = "".join(f'<th class="px-4 py-3 text-left font-semibold">{html.escape(h)}</th>' for h in headers)
    body = "".join(
        '<tr class="border-t border-slate-100">'
        + "".join(f'<td class="px-4 py-3">{html.escape(str(value))}</td>' for value in row)
        + "</tr>"
        for row in rows
    )
    return (
        '<div class="overflow-hidden rounded-xl border border-slate-200 bg-white shadow-sm">'
        f'<table class="w-full text-sm"><thead class="bg-slate-50 text-slate-500"><tr>{head}</tr></thead>'
        f"<tbody>{body}</tbody></table></div>"
    )
