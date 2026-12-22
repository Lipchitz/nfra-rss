# 政府政策 RSS（金融监管总局山东/青岛 + 宏观政策）

自动抓取国家金融监督管理总局山东监管局、青岛监管局的行政许可批复
（监管局本级 / 监管分局本级 / 监管支局本级），生成带全文的 RSS 订阅源。

- 金融监管订阅地址：https://lipchitz.github.io/nfra-rss/rss.xml
- 宏观政策订阅地址：https://lipchitz.github.io/nfra-rss/macro.xml
  （发改委政策 5 个分栏目、财政部政策发布、交通运输部规章/规范性文件/
  其他政策性文件、中国政府网最新政策，`macro_scraper.py` 生成）
- 更新频率：每天北京时间 00:00 由 GitHub Actions 自动运行 `scraper.py`
- 数据来源：总局官网公开 JSON 接口
  （`cbircweb/DocInfo/SelectDocByItemIdAndChild` 列表 +
  `cbircweb/static/doc/{docId}/getDocById` 全文），纯标准库实现，无第三方依赖

## 部署

1. 仓库 Settings -> Pages：Source 选 `Deploy from a branch`，
   Branch 选 `main`、目录选 `/docs`，保存。
2. Actions 标签页手动运行一次 `Update NFRA RSS Feed` 验证。
