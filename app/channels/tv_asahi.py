import asyncio
import datetime
import itertools
import logging
import re
from zoneinfo import ZoneInfo

import httpx
from async_lru import alru_cache
from bs4 import BeautifulSoup, Tag
from pydantic import HttpUrl

from app.channel import Channel, Program, Schedule
from app.config import settings
from app.utils.http import fetch_text_with_retry

logger = logging.getLogger(__name__)

PROGRAM_HREF_DATE_PATTERN = re.compile(r"/pr/contents/(\d{8})_")


def parse_program_href_date(href: str) -> datetime.datetime:
    match = PROGRAM_HREF_DATE_PATTERN.search(href)

    if not match:
        raise ValueError(f"Invalid program href: {href}")

    return datetime.datetime.strptime(match.group(1), "%Y%m%d").replace(
        tzinfo=ZoneInfo("Asia/Tokyo")
    )


def calc_start_from_url_date_hours_and_minutes(
    url_date: datetime.datetime, hours: int, minutes: int
) -> datetime.datetime:
    # Why not use the URL date as-is: before 6:00 the URL date is the day
    # before the start date.
    return url_date + datetime.timedelta(
        days=1 if hours < 6 else 0, hours=hours, minutes=minutes
    )


def parse_new_day_table(new_day_table) -> Program:
    min_span = new_day_table.find("span", class_="min")
    prog_name_span = new_day_table.find("span", class_="prog_name")
    expo_org_span = new_day_table.find("span", class_="expo_org")
    prog_name_span_a = prog_name_span.find("a")
    href = prog_name_span_a["href"]

    hours_str, minuts_str = min_span.text.strip().split(":")

    return Program(
        title=prog_name_span.text.strip(),
        url=HttpUrl("https://www.tv-asahi.co.jp/" + href),
        description=expo_org_span.text.strip() if expo_org_span else "",
        start=calc_start_from_url_date_hours_and_minutes(
            url_date=parse_program_href_date(href),
            hours=int(hours_str),
            minutes=int(minuts_str),
        ),
    )


def parse_bangumi_list_td(bangumi_list_td) -> tuple[Program, ...]:
    new_day_tables = bangumi_list_td.find_all("table", class_="new_day")

    return tuple(parse_new_day_table(new_day_table) for new_day_table in new_day_tables)


def parse_html(html: str) -> tuple[Program, ...]:
    soup = BeautifulSoup(html, "html.parser")

    tt_day_tr = soup.find("tr", id="ttDay")
    if not isinstance(tt_day_tr, Tag):
        raise ValueError("ttDay not found")

    day_tds = tt_day_tr.find_all("td", class_=lambda x: x != "none")
    bangumi_list_tds = soup.find_all("td", attrs={"valign": "top"})

    assert len(day_tds) == len(bangumi_list_tds) == 7

    return tuple(
        itertools.chain.from_iterable(
            parse_bangumi_list_td(td) for td in bangumi_list_tds
        )
    )


async def fetch_programs(client: httpx.AsyncClient, url: str) -> tuple[Program, ...]:
    html = await fetch_text_with_retry(client, url)

    try:
        return parse_html(html)
    except (ValueError, AttributeError):
        html_preview = html[:500] if html else "(empty)"
        logger.exception(f"HTML parse error for {url}, html_preview={html_preview!r}")
        raise


class TvAsahi(Channel):
    @property
    def channel_name(self) -> str:
        return "テレビ朝日"

    @alru_cache(ttl=settings.schedule_cache_ttl_seconds)
    async def fetch_schedule(self, client: httpx.AsyncClient) -> Schedule:
        urls = [
            "https://www.tv-asahi.co.jp/bangumi/index.html",
            "https://www.tv-asahi.co.jp/bangumi/next.html",
        ]
        tasks = [fetch_programs(client, url) for url in urls]
        results = await asyncio.gather(*tasks)
        programs = list(itertools.chain.from_iterable(results))

        return Schedule(
            channel_name=self.channel_name,
            channel_url=HttpUrl("https://www.tv-asahi.co.jp/bangumi/"),
            programs=programs,
        )


tv_asahi = TvAsahi()
