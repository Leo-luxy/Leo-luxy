# GitHub 主页部署指南（Leo-luxy）

本目录已预置好完整的 Bento 极简风个人主页配置与真实数据渲染结果，推送到同名仓库 `Leo-luxy/Leo-luxy` 即可在 GitHub 主页展示。

## 1. 一键创建并推送同名公开仓库（推荐）

在终端中进入本目录并执行：

```bash
cd /Users/luxinyu/PycharmProjects/测试/Leo-luxy
git init -b main
git add .
git commit -m "init: GitHub profile Bento & snake"
gh repo create Leo-luxy --public --source=. --push
```

> **提示**：GitHub 个人主页只会展示与用户名完全同名的 **Public** 仓库（`Leo-luxy/Leo-luxy`）根目录下的 `README.md`。

### 网页端备选方式

如果不想使用命令行 `gh`：
1. 登录 GitHub，点击右上角 `+` → `New repository`，仓库名填 `Leo-luxy`，权限选 **Public**。
2. 按照页面提示将本地仓库关联并推送到 `main` 分支：
   ```bash
   git init -b main
   git add .
   git commit -m "init: GitHub profile Bento & snake"
   git remote add origin https://github.com/Leo-luxy/Leo-luxy.git
   git push -u origin main
   ```

## 2. 触发首次 Actions 生成贪吃蛇热力图

推送完成后，贪吃蛇动图需要由 GitHub Actions 生成到 `output` 分支：

- **命令行触发**：
  ```bash
  gh workflow run update-profile.yml
  ```
- **网页端触发**：
  打开 `https://github.com/Leo-luxy/Leo-luxy/actions`，点击左侧 `Update Profile Bento & Snake` → 右侧 `Run workflow`。

等待约 30 秒工作流变绿后，`output` 分支会自动生成 `github-snake.svg` 与 `github-snake-dark.svg`，刷新你的 GitHub 主页即可看到完整效果。此后工作流会在每天 **UTC 00:00（北京时间 08:00）** 自动同步最新代码分布与贡献热力图。

## 3. 后续修改个人文案与技术栈

所有个人展示文案均集中在 [`profile.json`](./profile.json) 中：
- `display_name` / `affiliation` / `headline` / `bio`：顶部名片展示文案
- `tech_stack`：顶部技能胶囊标签与圆点配色
- `exclude_language_repos`：计算语言占比时排除的仓库列表（默认排除 `Leo-luxy` 自身）
- `cadence_weeks`：右侧活跃曲线展示的最近周数（默认 `16` 周）

修改 `profile.json` 并推送到 `main` 后，GitHub Actions 会自动重新渲染 `assets/bento-light.svg` 与 `assets/bento-dark.svg`。
