# 方舟档案馆（ArkArchive）

> 「方舟」档案系统下线了，源码和运行环境都没有保留，只剩两个版本的服务端二进制、几份配置和通信日志。
> 审计记录里有一处说不通：一个早已下架的档案工具留下了成功调用的记录，而一份本该销毁的档案被访问过，
> 日志里却没有它的内容。把那份档案解开。

附件约 10 MB，全部离线作答；作答不涉及任何网络操作。audit.log 中的
ark-gw01 网关记录仅为背景叙事，与作答无关。

## 目录结构

```text
ark_archive/
├── README.md                  本文件
├── bin/
│   ├── ark-mcp-server         服务端 v2.3.0
│   └── ark-mcp-server.fix     服务端 v2.3.1
├── config/
│   ├── server.yaml            部署配置
│   ├── toolsets.json          Toolset 成员表
│   └── deployment.snapshot    版本时间线
├── evidence/
│   ├── session_01.jsonl       网关会话抓取
│   ├── session_02.jsonl       网关会话抓取
│   ├── session_03.jsonl       网关会话抓取
│   ├── audit.log              审计日志
│   ├── incident_report.txt    事件 INC-2026-0917-04 现场记录
│   ├── seal_attempts.jsonl    封存房作业记录
│   └── archive.pack           自研格式归档
└── metadata/
    ├── build.info             构建身份
    ├── calibration.plate      封存房排印文件
    ├── format_notes.bin       内部备忘
    └── checksums.txt          全部文件 SHA-256
```

## 二进制说明

两个 ELF 均为 x86_64 / 动态链接 Linux 可执行文件，发布构建不带符号表。
服务端通过 stdio JSON-RPC 与网关通信，会话令牌由控制 sidecar 签发
（unix socket `ARK_CONTROL_SOCK`）；sidecar 未随附件交付，因此服务进程
无法脱离生产环境启动——这是设计使然，题目只需要静态分析与离线证据。

## 提交要求

完整 Flag 为解出的封存短语，两段拼接后原样提交。
