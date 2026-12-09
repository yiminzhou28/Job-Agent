"""Watch plain web pages (e.g. a chair's HiWi page) for new job links.

Many university chairs post HiWi / studentische Hilfskraft offers as simple
lists of links or PDFs with no feed. This source reads such a page, keeps the
links whose text matches job words, and reports the ones not seen before.
"""
from __future__ import annotations

import re
from urllib.parse import urljoin

from ..http import get_text
from ..models import Job

JOB_WORDS = re.compile(r"hiwi|hilfskraft|werkstudent|tutor|praktikum|intern|stelle|job|"
                       r"abschlussarbeit|student assistant|research assistant", re.I)
_LINK = re.compile(r"<a\b[^>]*href=[\"']([^\"'#]+)[\"'][^>]*>(.*?)</a>", re.I | re.S)


def parse_links(base_url: str, html: str, label: str) -> list[Job]:
    jobs, seen = [], set()
    for href, inner in _LINK.findall(html):
        text = re.sub(r"<[^>]+>|\s+", " ", inner).strip()
        if len(text) < 6 or not JOB_WORDS.search(text):
            continue
        url = urljoin(base_url, href)
        if url in seen:
            continue
        seen.add(url)
        jobs.append(Job(source=f"watch:{label}", ats="watch", title=text[:160], company=label,
                        location="München", url=url, apply_url=url))
    return jobs


def watch_page(url: str, label: str) -> list[Job]:
    return parse_links(url, get_text(url, headers={"Accept": "text/html"}), label)
