import html
import os
import smtplib
from datetime import datetime, timedelta, timezone
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText

import requests


def required_env(name):
    value = os.getenv(name)
    if not value:
        raise RuntimeError(f"Missing required environment variable: {name}")
    return value


def get_repositories():
    today = datetime.now(timezone.utc).date()
    week_ago = today - timedelta(days=7)
    minimum_stars = os.getenv("MINIMUM_STARS", "50")
    language = os.getenv("GITHUB_LANGUAGE", "").strip()

    query_parts = [f"created:>{week_ago.isoformat()}", f"stars:>{minimum_stars}"]
    if language:
        query_parts.append(f"language:{language}")

    headers = {
        "Accept": "application/vnd.github+json",
        "User-Agent": "github-weekly-trending",
    }
    token = os.getenv("GITHUB_TOKEN")
    if token:
        headers["Authorization"] = f"Bearer {token}"

    response = requests.get(
        "https://api.github.com/search/repositories",
        params={
            "q": " ".join(query_parts),
            "sort": "stars",
            "order": "desc",
            "per_page": os.getenv("RESULT_COUNT", "20"),
        },
        headers=headers,
        timeout=30,
    )
    response.raise_for_status()
    return response.json()["items"]


def render_email(repositories):
    today = datetime.now(timezone.utc).date()
    week_ago = today - timedelta(days=7)
    title = "GitHub 每周热门项目"

    if not repositories:
        items = "<p>最近 7 天没有找到符合筛选条件的项目。</p>"
    else:
        rows = []
        for index, repository in enumerate(repositories, start=1):
            name = html.escape(repository["full_name"])
            url = html.escape(repository["html_url"], quote=True)
            description = html.escape(repository.get("description") or "暂无项目描述")
            language = html.escape(repository.get("language") or "未知")
            rows.append(
                f"<li><strong>{index}. <a href=\"{url}\">{name}</a></strong>"
                f"<br>{description}"
                f"<br>⭐ {repository['stargazers_count']}"
                f"　🍴 {repository['forks_count']}"
                f"　💻 {language}</li>"
            )
        items = "<ol>" + "".join(rows) + "</ol>"

    html_body = (
        f"<html><body><h2>{title}</h2>"
        f"<p>统计范围：{week_ago} 至 {today}（UTC）</p>{items}"
        "</body></html>"
    )
    return title, html_body


def send_email(subject, html_body):
    smtp_user = required_env("SMTP_USER")
    smtp_password = required_env("SMTP_PASSWORD")
    email_to = required_env("EMAIL_TO")
    smtp_host = required_env("SMTP_HOST")
    smtp_port = int(os.getenv("SMTP_PORT", "465"))

    message = MIMEMultipart("alternative")
    message["Subject"] = subject
    message["From"] = smtp_user
    message["To"] = email_to
    message.attach(MIMEText(html_body, "html", "utf-8"))

    with smtplib.SMTP_SSL(smtp_host, smtp_port, timeout=30) as server:
        server.login(smtp_user, smtp_password)
        server.sendmail(smtp_user, [email_to], message.as_string())


if __name__ == "__main__":
    repositories = get_repositories()
    subject, body = render_email(repositories)
    send_email(subject, body)
    print(f"Sent {len(repositories)} repositories to EMAIL_TO")
