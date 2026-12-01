# MobaXterm_CN

MobaXterm 26.6 简体中文本地化**补丁工具**。纯 Python 实现，不依赖任何十六进制固定偏移，直接解析 PE 资源与 Delphi 字符串结构，对官方原版主程序**只读**处理、另存汉化副本，Personal 版与 Professional 版主程序同构，均可处理。

> 本仓库只包含补丁脚本与翻译词典，**不提供、不分发 MobaXterm 本体或任何修改后的可执行文件**。请自备官方原版后在本地自行打补丁。

## 特性

- 纯 Python 标准库 + [`pefile`](https://github.com/erocarrera/pefile)，无外部资源编辑器、无壳相关工具
- 按字符串**内容**匹配译文，而非写死文件偏移，版本内通用性强
- 全程等长 / 重建资源，保留 PE 节结构；对无结构保护、强行修改会导致崩溃的字符串主动跳过
- 占位符（`%s`、`%d` 等）个数与顺序校验一致才替换，避免格式化参数错位
- 内置“内部标识符保护”清单：路径宏、组件名、内部枚举等运行时字符串保留英文，杜绝汉化破坏网络连接等功能
- 输入文件只读，结果写入新文件，可随时回滚

## 效果预览

以下截图均由本仓库补丁对官方原版打补丁后在空白配置下截取，不含任何个人会话信息。

主界面（菜单、工具栏、快速连接、会话入口全部中文化）：

![主界面](images/01-main-ui.png)

新建会话——会话类型选择（协议专有名词保留原文，通用项中文化）：

![会话类型选择](images/02-session-types.png)

SSH 会话设置（基础 / 高级 / 终端 / 网络 / 书签等标签页与字段汉化，采用“英文 (中文)”追加策略兼容程序匹配）：

![SSH 会话设置](images/03-ssh-settings.png)

## 目录结构

```
MobaXterm_CN/
├── build_all.py          # 端到端入口：DFM + RT_STRING + CODE + EXEFILE -> 汉化 PE
├── pe_rsrc.py            # PE 资源树读取与 .rsrc 重建（末节扩容、移除失效签名目录）
├── trans.py              # DFM / RT_STRING 字符串改写器，含占位符保护
├── code_patch.py         # CODE 节结构化 AnsiString 等长补丁（含内部串保留英文保护）
├── code_keep_english.json# CODE 节必须保留英文的内部字符串清单（路径宏/组件名/枚举）
├── build_separams.py     # SEPARAMS / HOTKEYS 文本汉化与 LZMA alone 重打包
├── dict_dfm.json         # 窗体（DFM）翻译词典
├── dict_code.json        # 代码段（CODE）翻译词典
├── separams_map.json     # 会话设置 / 热键翻译规则（追加映射 + 整值映射）
└── requirements.txt
```

## 环境要求

- Windows（处理目标为 32 位 Delphi Windows 程序）
- Python 3.8 及以上（64 位 Python 亦可，目标程序架构不影响脚本）
- 依赖 [`pefile`](https://pypi.org/project/pefile/)

## 快速开始

```powershell
# 1. 安装依赖
py -m pip install -r requirements.txt

# 2) 对官方原版打补丁（不会改动原文件）
py build_all.py "MobaXterm_Personal_26.6.exe" "MobaXterm_26.6_CN.exe"
```

结束后控制台会打印各部分命中统计，例如：

```
DFM 窗体: 64  DFM 命中: 2378
RT_STRING 命中: 46
CODE: {'ansi_hit': 1817, 'raw_skip': 331, 'too_long': 47, 'kept_english': 508}
EXEFILE: [('EXEFILE', 'SEPARAMS'), ('EXEFILE', 'HOTKEYS')]
```

将生成的汉化 exe 放回便携版目录（建议先把原主程序改名为 `.bak` 留底），同目录的授权文件、`MobaXterm.ini` 会话、插件均无需改动。

## 汉化原理

MobaXterm 是未加壳的 32 位 Delphi 程序，界面文本分布在四类位置，本工具分别处理：

1. **DFM 窗体资源（RT_RCDATA，`TPF0` 签名）**：Delphi 二进制窗体，内含菜单、按钮、控件的 Caption。逐节点解析 value 类型（短串 / AnsiString / UTF-16 / UTF-8），从后往前按编码重写并改写长度，GBK 短串超长时自动升级为长串类型。共处理 64 个窗体。
2. **RT_STRING 字符串表**：UTF-16-LE 标准块，逐槽等长改写。
3. **CODE 节硬编码 AnsiString 常量**：仅处理具有 `[refcount=FFFFFFFF][u32 长度][字符][0x00]` 强结构特征的字符串，回写 4 字节长度前缀并以 `0` 填充保持等长；没有该结构保护的裸字符 run 经实测改动会触发 Application Error，一律跳过。此外，凡命中 `code_keep_english.json` 清单的字符串，即使带强结构也保留英文：它们是参与运行时路径模板替换或内部标识判断的常量（而非界面文案），一旦翻译会使程序按英文原值匹配失败，典型后果是 `_MobaFolder_` / `_AppDataDir_` 等路径宏失效、内置组件目录解析异常，进而导致内置 SSH 会话 `Network error: Connection timed out`。
4. **EXEFILE 自定义资源里的 SEPARAMS / HOTKEYS**：两者为 13 字节头的 LZMA alone 流，按原 `lc/lp/pb`、字典大小解压为 GBK 文本。会话设置的 Caption 采用“英文 (中文)”追加策略以兼容程序按英文原值匹配，分区名 / 占位值整值翻译，再用相同 LZMA 参数重打包并写回显式解压长度。

翻译词典由早期版本官方包与其社区汉化成品逐字节对照提取、按英文内容建库，因此不依赖固定地址。

## 覆盖范围与已知保留项

已汉化：主菜单、工具栏、按钮、快捷入口、64 个窗体控件、会话设置（SEPARAMS）、热键提示、大部分运行时文本与字符串表常量。

按设计保留英文 / 不处理：

- 自定义加密的 MOBASE / XW 子模块（内嵌 MobaKeyGen、MoTTY 等）
- HTML 帮助（TXTRES）、更新日志（CHANGELOG）
- GBK 编码后长于原串的少量 CODE 字符串、无结构保护的裸字符串
- CODE 节中 153 类内部字符串（`_MobaFolder_`、`_AppDataDir_` 等路径宏，`MobaTextEditor`、`MultiExec` 等组件名，`disabled`、`none` 等内部枚举，完整清单见 `code_keep_english.json`）保留英文：它们是程序内部路径模板与标识符而非界面文案，翻译会导致组件路径解析失败、SSH 连接超时。该取舍与公认可用的早期社区汉化成品实际行为对齐，界面观感几乎不受影响（资源层窗体文本仍全部中文化）
- 终端内服务器返回内容、检查更新弹窗、`Redirect webauthn` / `URL` 等专有名词
- 因内容被修改，原 Authenticode 数字签名必然失效，重建时会清空安全目录（属预期现象，不影响运行）

## 免责声明

- 本项目仅用于软件本地化技术学习与个人研究交流，**不 affiliated with Mobatek**；MobaXterm 名称、商标及软件版权均归其权利人所有，请通过官方渠道购买和使用正版。
- 本仓库不分发 MobaXterm 本体或其衍生二进制；使用者自行提供原版、自行承担打补丁与使用结果的全部风险。
- 请勿将汉化产物用于商业再分发；如权利人认为本项目内容不妥，请联系作者删除。

## 致谢

汉化思路与早期翻译语料参考了社区项目 [`wzsx150/MobaXterm_CN`](https://github.com/wzsx150/MobaXterm_CN)，在此致谢；本仓库在此基础上为 26.6 版本重写了纯 Python 的 PE / DFM / LZMA 处理实现。

## 交流与反馈

欢迎对软件本地化、Delphi/PE 资源与逆向感兴趣的同道交流，也欢迎提交 Issue 反馈未汉化的窗口、误译或新版本适配问题。

- 邮箱：[hellsun@gmail.com](mailto:hellsun@gmail.com)
- Issue：直接在本仓库 [Issues](https://github.com/AIdotRUN/MobaXterm_CN/issues) 留言

提交问题时请附英文原文与所在窗口截图；出于版权与隐私考虑，请勿上传 MobaXterm 本体或包含主机、密钥信息的配置文件。

## 许可证

代码部分基于 [MIT License](LICENSE) 发布。翻译词典为社区本地化成果的整理与衍生，权利与使用限制遵循上述免责声明。
