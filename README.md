# changshi-outlet · 「常识补给站 · 出片台」更新仓库

这个仓库**不是完整源码**，只负责两件事：

1. **新电脑第一次装**：从 [Releases](https://github.com/luyou1256/changshi-outlet/releases/latest) 下载全量包
   `changshi-outlet-full-vX.Y.Z.zip`（约 90MB，自带 Python 运行时），解压 → 双击 `setup.bat` → 双击桌面快捷方式。
2. **已有电脑自动更新**：出片台网页顶栏「检查更新」→ 橙色「发现 vX.Y.Z · 立即更新」→ 自动下载改动文件、校验、覆盖、重启。
   页面加载时也会自动查一次。更新是**增量**的，只下 sha256 变了的文件（通常几 MB），不用重下全量包。

## 仓库里有什么

| 路径 | 用途 |
|---|---|
| `latest.json` | 最新版本清单：`version`、更新说明、每个文件的 `sha256` / `size` / `enc` / `repo` |
| `releases/vX.Y.Z/files/...` | 增量更新用的程序与数据文件（二进制存成 `.b64`，按版本号分目录避免被镜像缓存旧内容） |
| Releases 附件 `changshi-outlet-full-vX.Y.Z.zip` | 全量部署包（新电脑安装用） |

## 打不开 GitHub 时

下载页可以在链接前加镜像前缀：

- `https://gh-proxy.org/https://github.com/luyou1256/changshi-outlet/releases/latest`
- `https://gh-proxy.com/https://github.com/luyou1256/changshi-outlet/releases/latest`

出片台自己的更新下载已经内置了线路切换：GitHub 直连 → gh-proxy.org → gh-proxy.com → jsDelivr → fastly jsDelivr，不用手动处理。

## 包里不包含什么

- 任何 API Key（全量包里 `data/ai-config.json` 的密钥字段已清空，第一次用去网页「设置」里填）
- 视频成品和封面图片（在本机输出目录里）
- 各台电脑的本机状态：输出目录设置、AI Key、待处理编辑等由每台电脑自己保留，更新时不会被覆盖

## 版本说明

每个版本的更新内容见 [Releases](https://github.com/luyou1256/changshi-outlet/releases) 里的说明，或出片台页面「版本记录」。
