# KCG食品英文标签生成器

在本机浏览器中制作、编辑和打印食品英文标签，支持 Windows 和 macOS。

**免安装版直接下载：** [Windows](https://github.com/Henry8109/-/releases/latest/download/KCG-Windows-x64.zip) · [Mac（Apple 芯片）](https://github.com/Henry8109/-/releases/latest/download/KCG-Mac-AppleSilicon.zip) · [Mac（Intel 芯片）](https://github.com/Henry8109/-/releases/latest/download/KCG-Mac-Intel.zip)

登录 GitHub 后点击对应链接，完整解压并双击应用即可打开浏览器，不需要安装 Python。

- 单食品标签（标准竖版、**FDA 横版 Tabular**、**FDA 双列 Dual-Column 每份+整包**）及组合食品标签（原版多表、清晰打印独立多表、**北美多列合并表 Aggregate Display**，最多 16 个口味/料包）。
- 100×100 mm、80×80 mm、100×50 / 120×60 / 120×100 / 100×150 / 100×200 mm 及 20–300 mm 自定义尺寸；文字格式编辑、实时预览与 4 项美国标签防呆提醒。
- **本地包装照片 OCR**（自动 90°/180°/270° 扶正、营养成分表抗倾斜识别、原图旋转与框选局部重识）及 **粘贴文本智能解析**（支持整品与单个口味/料包定向填入，默认仅补空白防覆盖）。
- 双语 Excel 模板、批量导入与导出、中国每 100g 营养数据自动换算。
- 实际尺寸矢量 PDF 导出，内嵌字体与矢量文字；导出后显示实际文件位置。
- React + Ant Design 现代桌面工作台界面；本地产品资料库、回收站、30 天自动备份与恢复。

## 直接下载打开（推荐）

进入 [Releases 下载页面](https://github.com/Henry8109/-/releases/latest)，选择与你电脑对应的 ZIP：Windows-x64、Mac-AppleSilicon 或 Mac-Intel。完整解压后双击 `.exe` 或 `.app`，自动打开浏览器，无需安装 Python。发布页尚无下载文件时，说明首次自动打包仍未完成；请在仓库 Actions 查看进度。不要下载页面自动提供的 Source code ZIP 作为可运行软件。

免安装版的产品资料统一保存在桌面 `KCG食品英文标签生成器` 文件夹，更新应用保留该文件夹。Mac 未签名应用首次运行可能需要在「系统设置 → 隐私与安全性」中允许打开。

## 从源码运行

需要 **Python 3.12 或更新版本**。完整下载或克隆本仓库，保留 `程序` 子目录和字体图片。
（日常直接运行**不需要安装 Node.js**，编译好的前端资源已随 `程序/app.js` 和 `程序/style.css` 一同提供。）

### macOS

```bash
cd 程序
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
cd ..
bash 启动软件.command
```

### Windows（PowerShell 或命令提示符）

```powershell
cd 程序
py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
cd ..
.\启动软件-Windows.bat
```

> `requirements.txt` 包含 PDF/Excel 与本地离线 OCR 依赖（`reportlab`、`openpyxl`、`rapidocr`、`onnxruntime`、`zhconv`）。首次安装需要联网，安装完成后即可完全离线使用。

也可以手动在终端前台启动（方便查看日志或自定义端口）：

```powershell
cd 程序
.\.venv\Scripts\python.exe app.py          # 默认 http://127.0.0.1:8765/
.\.venv\Scripts\python.exe app.py --port 8766
```

以后直接使用根目录启动文件，在浏览器打开 <http://127.0.0.1:8765/>。网页服务只接受本机连接。

## 前端界面开发与构建（React + Ant Design）

仅在需要修改前端界面源码（`frontend/src/`）时才需要 **Node.js 18+**。编译产物会自动输出到 `程序/app.js` 与 `程序/style.css`：

```powershell
cd frontend
npm install
npm run build
```

构建完成后，重启或刷新本地 Python 服务（浏览器按 `Ctrl + F5` 强刷）即可看到最新界面。

## 资料保存

资料自动保存在项目文件夹下的 `产品数据`、`工作状态`、`备份`、`导出文件` 等目录。更新代码时保留这些目录；迁移电脑时复制整个软件文件夹。

仓库只包含源码、运行所需资产和说明；`.gitignore` 使用允许列表，防止将产品资料、浏览器迁移草稿、备份、导入文件、导出 PDF/Excel、日志和本机历史记录误上传。模板在网页中按当前字段动态生成。

支持通过 `FOOD_LABEL_WORKSPACE_DIR` 指定资料根目录，或通过 `FOOD_LABEL_DATA_DIR` 单独指定产品库位置。不要将资料目录配置到共享源码或他人的产品目录。

详细操作见 [使用说明](使用说明.md) 和 [程序说明](程序/README.md)。

## 开发验证

在 `程序` 目录安装 `requirements-dev.txt` 后，可运行核心测试套件：

```powershell
cd 程序
.\.venv\Scripts\python.exe -m unittest -v test_app test_combo_data test_combo_layout test_combo_api test_readable_layout test_aggregate_layout test_us_templates test_ocr_service test_import_template
```

测试使用临时资料库；建议将工作目录覆盖到临时目录，避免测试工具接触日常使用的产品数据。`test_search.cjs` 可用 Node.js 单独运行。

软件处理标签排版和数值换算；示例数值用于功能演示，正式打印前请核对自己的原始产品资料。
