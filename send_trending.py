import html
import json
import os
import re
import smtplib
from datetime import datetime, timedelta, timezone
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText

import requests


CACHE_PATH = os.getenv("SUMMARY_CACHE", "summary_cache.json")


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


def load_cache():
    if not os.path.exists(CACHE_PATH):
        return {}
    try:
        with open(CACHE_PATH, "r", encoding="utf-8") as handle:
            data = json.load(handle)
            if isinstance(data, dict):
                return data
    except (OSError, json.JSONDecodeError):
        pass
    return {}


def save_cache(cache):
    try:
        with open(CACHE_PATH, "w", encoding="utf-8") as handle:
            json.dump(cache, handle, ensure_ascii=False, indent=2)
    except OSError:
        pass


def collect_missing(repositories, cache):
    missing = []
    for repo in repositories:
        key = repo["full_name"]
        cached = cache.get(key)
        if not cached or not cached.get("summary"):
            missing.append(repo)
    return missing


def build_prompt(repositories):
    items = []
    for index, repo in enumerate(repositories, start=1):
        description = repo.get("description") or "无"
        topics = ", ".join(repo.get("topics") or [])
        language = repo.get("language") or "未知"
        items.append(
            f"{index}. full_name: {repo['full_name']}\n"
            f"   description: {description}\n"
            f"   language: {language}\n"
            f"   topics: {topics}"
        )
    joined = "\n".join(items)
    return (
        "你是一名熟悉 GitHub 开源生态的技术编辑。请基于以下仓库信息，"
        "为每个项目生成一段 50–80 个汉字的中文简介，简洁、专业、突出用途与亮点。\n"
        "必须只输出一个合法的 JSON 对象，不要包含任何解释、Markdown 或代码块，"
        "格式为：{\"summaries\": [{\"full_name\": \"owner/repo\", \"summary\": \"...\"}, ...]}。\n"
        "顺序与编号一致，full_name 严格匹配输入。\n\n"
        f"{joined}"
    )


def call_minimax(repositories):
    api_key = os.getenv("OPENAI_API_KEY")
    if not api_key:
        raise RuntimeError("Missing OPENAI_API_KEY for summary generation.")

    base_url = os.getenv("OPENAI_BASE_URL", "https://api.minimaxi.com").rstrip("/")
    model = os.getenv("OPENAI_MODEL", "MiniMax-M3")
    prompt = build_prompt(repositories)

    payload = {
        "model": model,
        "messages": [{"role": "user", "content": prompt}],
        "max_completion_tokens": int(os.getenv("OPENAI_MAX_TOKENS", "2000")),
        "temperature": 0.4,
    }
    response = requests.post(
        f"{base_url}/v1/chat/completions",
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        },
        json=payload,
        timeout=60,
    )
    response.raise_for_status()
    body = response.json()
    content = body["choices"][0]["message"]["content"].strip()

    match = re.search(r"\{.*\}", content, re.DOTALL)
    if not match:
        raise RuntimeError(f"LLM response missing JSON: {content[:200]}")
    parsed = json.loads(match.group(0))
    summaries = {item["full_name"]: item["summary"].strip() for item in parsed.get("summaries", [])}
    return summaries


def generate_summaries(repositories, cache):
    missing = collect_missing(repositories, cache)
    if missing:
        try:
            generated = call_minimax(missing)
            for full_name, summary in generated.items():
                cache[full_name] = {
                    "summary": summary,
                    "generated_at": datetime.now(timezone.utc).isoformat(),
                }
            save_cache(cache)
        except Exception as exc:  # noqa: BLE001
            print(f"Summary generation failed: {exc}")

    for repo in repositories:
        entry = cache.get(repo["full_name"]) or {}
        repo["zh_summary"] = entry.get("summary") or (repo.get("description") or "暂无中文简介。")
    return repositories


def render_email(repositories):
    today = datetime.now(timezone.utc).date()
    week_ago = today - timedelta(days=7)
    title = "GitHub 每周热门项目"

    rows = []
    for index, repo in enumerate(repositories, start=1):
        name = html.escape(repo["full_name"])
        url = html.escape(repo["html_url"], quote=True)
        summary = html.escape(repo.get("zh_summary") or "暂无中文简介。").replace("\n", "<br>")
        language = html.escape(repo.get("language") or "未知")
        description = html.escape(repo.get("description") or "暂无项目描述")
        rows.append(
            "<tr>"
            f"<td style=\"padding:8px 12px;border:1px solid #e1e4e8;text-align:center;\">{index}</td>"
            f"<td style=\"padding:8px 12px;border:1px solid #e1e4e8;\"><a href=\"{url}\" target=\"_blank\">{name}</a><br>"
            f"<span style=\"color:#6a737d;font-size:12px;\">{description}</span></td>"
            f"<td style=\"padding:8px 12px;border:1px solid #e1e4e8;\">{summary}</td>"
            f"<td style=\"padding:8px 12px;border:1px solid #e1e4e8;text-align:center;\">⭐ {repo['stargazers_count']}<br>🍴 {repo['forks_count']}</td>"
            f"<td style=\"padding:8px 12px;border:1px solid #e1e4e8;text-align:center;\">{language}</td>"
            "</tr>"
        )

    if not rows:
        table = "<p>最近 7 天没有找到符合筛选条件的项目。</p>"
    else:
        table = (
            "<table style=\"border-collapse:collapse;font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',sans-serif;font-size:14px;\" cellspacing=\"0\" cellpadding=\"0\">"
            "<thead><tr style=\"background:#f6f8fa;\">"
            "<th style=\"padding:8px 12px;border:1px solid #e1e4e8;\">#</th>"
            "<th style=\"padding:8px 12px;border:1px solid #e1e4e8;\">项目</th>"
            "<th style=\"padding:8px 12px;border:1px solid #e1e4e8;\">中文简介</th>"
            "<th style=\"padding:8px 12px;border:1px solid #e1e4e8;\">Star / Fork</th>"
            "<th style=\"padding:8px 12px;border:1px solid #e1e4e8;\">语言</th>"
            "</tr></thead><tbody>"
            + "".join(rows)
            + "</tbody></table>"
        )

    html_body = (
        "<html><body style=\"font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',sans-serif;color:#24292e;\">"
        f"<h2 style=\"border-bottom:1px solid #e1e4e8;padding-bottom:6px;\">{title}</h2>"
        f"<p style=\"color:#6a737d;font-size:13px;\">统计范围：{week_ago} 至 {today}（UTC）</p>"
        f"{table}"
        "<p style=\"color:#6a737d;font-size:12px;margin-top:24px;\">由 GitHub Actions 自动汇总，使用 MiniMax-M3 生成中文摘要。</p>"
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
    cache = load_cache()
    repositories = get_repositories()
    repositories = generate_summaries(repositories, cache)
    subject, body = render_email(repositories)
    send_email(subject, body)
    print(f"Sent {len(repositories)} repositories to EMAIL_TO")
