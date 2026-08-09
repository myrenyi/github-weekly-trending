# GitHub 每周热门项目邮件

该项目使用 GitHub Actions 每周一北京时间 09:00 执行，通过 GitHub Search API 查找最近 7 天创建、Star 数超过 50 的项目，按 Star 数排序后通过 SMTP 发送邮件。

邮件正文是 HTML 表格，包含项目、中文简介、Star / Fork、语言；中文简介通过 MiniMax-M3 在 GitHub Actions 中按需生成并缓存。

## MiniMax 摘要配置

在 `Settings → Secrets and variables → Actions` 中额外添加：

| Secret | 示例 |
| --- | --- |
| `OPENAI_API_KEY` | MiniMax 控制台颁发的 API Key |

`OPENAI_BASE_URL`、`OPENAI_MODEL`、`OPENAI_MAX_TOKENS` 已在 `weekly.yml` 中提供默认值；如需切换为其他兼容 OpenAI 的服务，可在 workflow 中修改。

## 配置 GitHub Secrets

在仓库的 `Settings → Secrets and variables → Actions` 中添加：

| Secret | 示例 |
| --- | --- |
| `SMTP_HOST` | `smtp.gmail.com`、`smtp.qq.com` 或 `smtp.163.com` |
| `SMTP_PORT` | `465` |
| `SMTP_USER` | 发件邮箱地址 |
| `SMTP_PASSWORD` | SMTP 授权码或应用专用密码 |
| `EMAIL_TO` | 收件邮箱地址 |

不要将邮箱密码直接写入代码。Gmail、QQ、163 邮箱通常都要求使用应用专用密码或 SMTP 授权码。

## 使用方式

1. 将本目录推送到 GitHub 仓库。
2. 添加上面的 Secrets。
3. 打开 `Actions`，选择 `Send GitHub Weekly Trending`。
4. 点击 `Run workflow` 手动测试一次。

工作流也会在每周一北京时间 09:00 自动执行。GitHub 的定时任务可能有几分钟延迟。

## 可选筛选

在 `.github/workflows/weekly.yml` 中修改：

- `RESULT_COUNT`：邮件中的项目数量。
- `MINIMUM_STARS`：最低 Star 数。
- `GITHUB_LANGUAGE`：语言，例如 `python`、`javascript`、`rust`；留空表示所有语言。

GitHub 没有公开稳定的 Trending API，因此这里使用 Search API 近似实现“每周热门”：统计最近 7 天创建且达到 Star 门槛的项目，并按总 Star 数排序。
