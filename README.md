# 国家金融监督管理总局（山东 / 青岛）RSS 自动生成

## 使用步骤
1. 在 GitHub 上新建一个公开仓库（例如 `nfra-rss`）。
2. 将本目录下的所有文件推送到该仓库的 `main` 分支。
3. 打开仓库的 **Settings -> Pages**：
   - **Source** 选择 `Deploy from a branch`
   - **Branch** 选择 `main`，目录选择 `/docs`，点击 **Save**。
4. 打开仓库的 **Actions** 标签页，手动点击一次 **Update NFRA RSS Feed -> Run workflow** 测试运行。
5. 之后每天**北京时间 00:00** 会自动抓取两个页面及每篇文章的全文，并更新到：
   `https://<你的GitHub用户名>.github.io/<仓库名>/rss.xml`
