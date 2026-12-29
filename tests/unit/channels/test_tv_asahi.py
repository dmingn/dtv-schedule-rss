import datetime
from unittest.mock import AsyncMock, patch
from zoneinfo import ZoneInfo

import httpx
import pytest

from app.channels.tv_asahi import (
    calc_start_from_url_date_hours_and_minutes,
    fetch_programs,
    parse_program_href_date,
)


def test_parse_program_href_date_reads_yyyymmdd_from_contents_path():
    # Arrange
    href = "/pr/contents/20270101_24872.html"

    # Act
    url_date = parse_program_href_date(href)

    # Assert
    assert url_date == datetime.datetime(2027, 1, 1, tzinfo=ZoneInfo("Asia/Tokyo"))


def test_parse_program_href_date_raises_when_contents_date_is_missing():
    # Arrange
    href = "/bangumi/index.html"

    # Act & Assert
    with pytest.raises(ValueError, match="Invalid program href"):
        parse_program_href_date(href)


@pytest.mark.parametrize(
    "url_date, hours, minutes, expected",
    [
        pytest.param(
            datetime.datetime(2027, 1, 1, tzinfo=ZoneInfo("Asia/Tokyo")),
            6,
            0,
            datetime.datetime(2027, 1, 1, 6, 0, tzinfo=ZoneInfo("Asia/Tokyo")),
            id="six_am_keeps_url_date",
        ),
        pytest.param(
            datetime.datetime(2026, 12, 31, tzinfo=ZoneInfo("Asia/Tokyo")),
            5,
            50,
            datetime.datetime(2027, 1, 1, 5, 50, tzinfo=ZoneInfo("Asia/Tokyo")),
            id="before_six_rolls_to_next_date",
        ),
    ],
)
def test_calc_start_from_url_date_hours_and_minutes_rolls_before_six(
    url_date, hours, minutes, expected
):
    # Arrange
    # Act
    start = calc_start_from_url_date_hours_and_minutes(url_date, hours, minutes)

    # Assert
    assert start == expected


@pytest.mark.parametrize(
    "invalid_html, expected_exception",
    [
        # HTML without ttDay element to trigger ValueError
        (
            "<html><body>No ttDay element</body></html>",
            ValueError,
        ),
        # HTML with ttDay and 7 dates/bangumi_list_tds but missing prog_name_span
        # to trigger AttributeError in parse_new_day_table
        (
            '<html><body><table><tr id="ttDay">'
            '<td class="not-none">1月1日(月)</td>'
            '<td class="not-none">1月2日(火)</td>'
            '<td class="not-none">1月3日(水)</td>'
            '<td class="not-none">1月4日(木)</td>'
            '<td class="not-none">1月5日(金)</td>'
            '<td class="not-none">1月6日(土)</td>'
            '<td class="not-none">1月7日(日)</td></tr></table>'
            '<td valign="top"><table class="new_day">'
            '<span class="min">12:00</span>'
            "</table></td>"
            '<td valign="top"></td><td valign="top"></td>'
            '<td valign="top"></td><td valign="top"></td>'
            '<td valign="top"></td><td valign="top"></td></body></html>',
            AttributeError,
        ),
    ],
)
async def test_fetch_programs_logs_html_parse_error(
    caplog, invalid_html, expected_exception
):
    mock_client = AsyncMock(spec=httpx.AsyncClient)

    with patch(
        "app.channels.tv_asahi.fetch_text_with_retry", return_value=invalid_html
    ):
        with caplog.at_level("ERROR"):
            with pytest.raises(expected_exception):
                await fetch_programs(mock_client, "http://example.com")

    assert len(caplog.records) >= 1
    assert any(
        "HTML parse error" in r.message and r.levelname == "ERROR"
        for r in caplog.records
    )
    assert any("html_preview" in r.message for r in caplog.records)
