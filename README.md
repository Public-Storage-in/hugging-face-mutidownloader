# Hugging Face 数据集分布式下载器

本项目使用 Ray 按文件分发 Hugging Face 仓库下载任务，并将结果写入火山引擎 TOS。当前推荐部署方式是：

```text
ECS Head
  └── Ray Head、Manifest、Driver
ECS Workers
  └── Ray Worker、Hugging Face 下载任务
所有 ECS
  └── FSX 挂载同一个 TOS bucket/prefix
```

Worker 先把文件下载到本机 SSD/NVMe 临时目录，校验完成后原子写入 FSX。FSX 使用 TOS Endpoint，不使用 S3 Endpoint。

## 目录结构

```text
src/hf_ray_downloader/   下载器源码
tests/                    单元测试
deploy/ecs/               ECS、FSX 和 Ray 部署脚本
pyproject.toml            Python 3.12 依赖与项目配置
uv.lock                   依赖版本锁定
README.md                 部署和运行说明
```

项目只保留 ECS 原生部署路径，不包含 Docker 或 Kubernetes 部署文件。

## 版本要求

- Python `3.12.x`
- Linux ECS，支持 `x86_64`；ARM64 需要确认 FSX 客户端支持的 ECS 机型
- Ray `>=2.40,<3`
- 同地域：火山引擎亚太东南（柔佛）
- TOS Region：`ap-southeast-1`
- FSX Endpoint：`https://tos-ap-southeast-1.ivolces.com`

项目明确要求 Python 3.12，Python 3.10 和 3.11 不支持。

## 获取项目

在本地打包或使用已生成的压缩包：

```bash
scp hf-ray-downloader-ecs.tar.gz root@<HEAD_PRIVATE_IP>:/root/
scp hf-ray-downloader-ecs.tar.gz root@<WORKER_PRIVATE_IP>:/root/
```

每台 ECS 解压：

```bash
cd /root
rm -rf hf-ray-downloader
mkdir -p hf-ray-downloader
tar -xzf hf-ray-downloader-ecs.tar.gz -C hf-ray-downloader
cd /root/hf-ray-downloader
```

## ECS 网络和权限

所有 ECS 使用私网 IP。安全组至少需要允许：

```text
Head TCP 6379       Ray GCS 和集群状态
Head TCP 10001      Ray Client，Driver 连接
Head TCP 8265       Ray Dashboard，仅建议内网访问
Head 到 Worker      Ray 节点通信端口
ECS 到 TOS          TCP 443
ECS 到 Hugging Face TCP 443
```

不要把 Ray 端口暴露到公网。

TOS 权限至少包含：

```text
ListBucket
HeadBucket
GetObject
PutObject
AbortMultipartUpload
```

如果 TOS 使用 SSE-KMS，还要授予对应 KMS 权限。

## 配置 ECS 环境

每台 ECS 执行：

```bash
cd /root/hf-ray-downloader
cp deploy/ecs/.env.example deploy/ecs/.env
vi deploy/ecs/.env
```

Head 示例：

```bash
HEAD_PRIVATE_IP=10.0.0.10
WORKER_PRIVATE_IP=

PROJECT_DIR=/root/hf-ray-downloader
PYTHON_BIN=python3.12
DATA_DIR=/data/hf-ray-downloader
HF_CACHE_DIR=/data/hf-ray-downloader/cache
HF_TEMP_DIR=/data/hf-ray-downloader/tmp

FSX_MOUNT_POINT=/mnt/hf-dataset
FSX_BUCKET=my-dataset-bucket
FSX_PREFIX=huggingface/org/dataset
FSX_REGION=ap-southeast-1
FSX_ENDPOINT=https://tos-ap-southeast-1.ivolces.com

FSX_AUTH_ROLE_TRN=trn:iam::<ACCOUNT_ID>:role/<ROLE_NAME>
FSX_CREDENTIAL_FILE=
HF_TOKEN=hf_xxxxxxxxx
```

Worker 的配置与 Head 相同，只修改：

```bash
WORKER_PRIVATE_IP=<当前 Worker 私网 IP>
```

所有节点必须使用相同的 `FSX_MOUNT_POINT`、`FSX_BUCKET` 和 `FSX_PREFIX`。

## 配置 FSX 认证

推荐使用 ECS 实例 IAM 角色免密挂载：

```bash
FSX_AUTH_ROLE_TRN=trn:iam::<ACCOUNT_ID>:role/<ROLE_NAME>
FSX_CREDENTIAL_FILE=
```

或者使用凭据文件，二选一：

```bash
sudo mkdir -p /root/.config/tos
sudo vi /root/.config/tos/credential.json
sudo chmod 600 /root/.config/tos/credential.json
```

凭据文件格式：

```json
{
  "VOLC_ACCESSKEY": "your-ak",
  "VOLC_SECRETKEY": "your-sk",
  "VOLC_SECURITY_TOKEN": ""
}
```

配置：

```bash
FSX_AUTH_ROLE_TRN=
FSX_CREDENTIAL_FILE=/root/.config/tos/credential.json
```

## 安装 FSX

每台 ECS 执行：

```bash
cd /root/hf-ray-downloader
sudo deploy/ecs/install-fsx.sh
fsx -v
```

脚本会根据 `x86_64` 或 `ARM64` 下载官方 FSX 客户端。FSX 客户端默认安装到 `/opt/fsx`，请预留安装空间和日志空间。

## 挂载 FSX

每台 ECS 执行：

```bash
sudo deploy/ecs/mount-fsx.sh
df -h /mnt/hf-dataset
deploy/ecs/verify-fsx.sh
```

脚本会使用以下关键挂载参数：

```text
region=ap-southeast-1
endpoint=https://tos-ap-southeast-1.ivolces.com
compatible_mode=true
tos_allow_delete
no_writeback_cache
```

其中 `compatible_mode=true` 和 `tos_allow_delete` 已固定加入挂载脚本。

## 安装 Python 3.12 和项目依赖

系统需要提供 `python3.12`、`python3.12-venv`、`curl`、`fuse` 和 `sudo`。

Debian、Ubuntu 或 veLinux DEB 系统可执行：

```bash
sudo apt-get update
sudo apt-get install -y python3.12 python3.12-venv python3.12-dev curl fuse
```

RPM 系统请安装发行版对应的 Python 3.12、venv/devel、curl 和 fuse 包。

确认版本：

```bash
python3.12 --version
```

必须输出 `Python 3.12.x`。然后每台 ECS 执行：

```bash
cd /root/hf-ray-downloader
deploy/ecs/install-deps.sh
.venv/bin/python --version
```

项目依赖会安装到：

```text
/root/hf-ray-downloader/.venv
```

如果使用内网 PyPI，先设置：

```bash
export PIP_INDEX_URL=https://<PYPI_MIRROR>/simple
```

## 启动 Ray Head

只在 Head ECS 执行：

```bash
cd /root/hf-ray-downloader
deploy/ecs/start-head.sh
```

脚本会等待 Head 进程存活，并通过 `ray status` 检查集群可用后才返回成功。

查看日志：

```bash
tail -f /data/hf-ray-downloader/ray-head.log
```

查看 Head 集群：

```bash
.venv/bin/ray status --address=auto
```

## 启动 Ray Worker

每台 Worker ECS 执行：

```bash
cd /root/hf-ray-downloader
WORKER_CPUS=16 deploy/ecs/start-worker.sh
```

脚本会等待 Worker 进程存活，并确认 Worker 私网 IP 已加入 Head 的 Ray 节点列表；校验失败时返回非零状态并打印对应日志尾部。

检查 Worker：

```bash
tail -f /data/hf-ray-downloader/ray-worker.log
.venv/bin/ray status --address=<HEAD_PRIVATE_IP>:6379
```

`6379` 用于 Ray 集群状态和节点通信，`10001` 只用于 Driver 的 Ray Client 连接。

## 配置下载任务

只在 Head ECS 创建配置：

```bash
cp deploy/ecs/config.example.yaml /data/hf-ray-downloader/config.yaml
vi /data/hf-ray-downloader/config.yaml
```

配置示例：

```yaml
repo:
  repo_id: org/dataset
  repo_type: dataset
  revision: main
  include: ["data/**"]
  exclude: [".gitattributes"]

storage:
  type: local
  root: /mnt/hf-dataset

state_db: /data/hf-ray-downloader/state/download.db
report_dir: /data/hf-ray-downloader/reports
temp_dir: /data/hf-ray-downloader/tmp
max_in_flight: 64
task_cpus: 1.0
task_memory_bytes: 1073741824
max_attempts: 5
base_backoff_seconds: 2
connect_timeout_seconds: 20
download_timeout_seconds: 600
verify_sha256: false
fail_fast: false
```

## ECS 规格建议

FSX 守护进程本身会占用约 0.7 GiB，Ray 还需要 raylet、Python worker、Dashboard 和系统进程的内存。ECS 规格建议如下：

| 节点 | 最低可用规格 | 生产建议 |
|---|---:|---:|
| Head | 4 GiB | 8 GiB |
| Worker | 32 GiB，16 vCPU | 32 GiB，16 vCPU |

4 GiB Worker 不建议使用。日志中的 3.75 GiB 总内存已经被 FSX、Ray 和系统进程占用，Ray 只能杀掉下载 worker。

```bash
WORKER_CPUS=16 deploy/ecs/start-worker.sh
```

`task_cpus: 1.0` 和 `task_memory_bytes: 1073741824` 使单台 16 核 Worker 理论上运行 16 个任务，每个任务向 Ray 申请 1 GiB。`max_in_flight: 64` 只是 Driver 的有界提交队列，不代表单台 Worker 会运行 64 个任务。

`FSX_PREFIX` 已经限制了挂载范围，所以 `storage.root` 使用 `/mnt/hf-dataset`，不要再次拼接 bucket 或 prefix。

## 生成 Manifest

只在 Head ECS 执行：

```bash
deploy/ecs/run-manifest.sh \
  /data/hf-ray-downloader/config.yaml
```

输出文件：

```text
/data/hf-ray-downloader/manifest.json
```

Manifest 会把 `main` 解析为固定 commit SHA。恢复任务时必须复用这个 Manifest，不要重新生成。

## 执行分布式下载

只在 Head ECS 执行：

```bash
deploy/ecs/run-download.sh \
  /data/hf-ray-downloader/config.yaml
```

下载过程中 Driver 只显示一行实时进度，内容包括：

```text
进度 128/2000 (6.4%) | 成功 126 | 失败 2 | 已耗时 1m32s | 预计剩余 22m10s
```

预计剩余时间根据当前已完成文件的平均耗时动态计算。任务结束后会换行并输出 JSON 汇总，详细文件列表写入报告目录。

Hugging Face 的未认证请求提示属于 warning，不会打印到终端；真正的 error 仍会进入任务结果和失败报告。公开数据集可以不设置 `HF_TOKEN`，私有或 gated 数据集必须设置只读 Token。

下载结果写入：

```text
/mnt/hf-dataset
```

对应 TOS：

```text
tos://<FSX_BUCKET>/<FSX_PREFIX>/
```

程序会自动跳过已经存在且大小正确的文件，失败文件会重试并记录到 SQLite。

下载结束后，报告写入 `/data/hf-ray-downloader/reports`：

```text
success-list.json       成功完成的文件列表，包含 succeeded 和 skipped
failed-list.json        失败文件列表，包含错误信息、尝试次数和耗时
failure-reasons.json    按失败原因聚合，包含原因、数量和文件路径
summary.json             本次任务汇总和报告文件路径
```

命令行最后的 JSON 汇总也会返回 `report_files`。失败报告示例：

```json
{
  "path": "data/train.parquet",
  "status": "failed",
  "size": 107330,
  "attempts": 5,
  "error": "TimeoutError: timed out"
}
```

## 验收

```bash
find /mnt/hf-dataset -type f | wc -l
du -sh /mnt/hf-dataset
sqlite3 /data/hf-ray-downloader/state/download.db \
  'select status, count(*) from files group by status;'
```

确认：

- Ray Worker 全部在线。
- 下载汇总中的 `failed` 为 `0`。
- FSX 文件数量与 Manifest 一致。
- TOS 文件总大小与 Manifest 一致。
- 随机抽样 Parquet、压缩包能够读取。

## 故障排查

Ray Head：

```bash
ps aux | grep '[r]ay'
ss -lntp | grep -E '6379|8265|10001'
cat /data/hf-ray-downloader/ray-head.log
```

Worker：

```bash
cat /data/hf-ray-downloader/ray-worker.log
.venv/bin/ray status --address=<HEAD_PRIVATE_IP>:6379
```

FSX：

```bash
mount | grep hf-dataset
df -h /mnt/hf-dataset
sudo ls -lah /var/log/fsx
```

如果出现 `Could not find any running Ray instance`，先确认 Head 已执行：

```bash
deploy/ecs/start-head.sh
.venv/bin/ray status --address=auto
```

## 停止和恢复

停止 Ray：

```bash
deploy/ecs/stop-ray.sh
```

恢复时：

```bash
deploy/ecs/start-head.sh
deploy/ecs/start-worker.sh
deploy/ecs/run-download.sh \
  /data/hf-ray-downloader/config.yaml \
  /data/hf-ray-downloader/manifest.json
```

不要删除 `manifest.json`、`download.db` 或 FSX 中已完成的文件。

## 本地测试

本项目要求 Python 3.12：

```bash
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -e '.[dev]'
python -m pytest
ruff check src tests
mypy src
```

打包项目：

```bash
tar -czf hf-ray-downloader-ecs.tar.gz \
  --exclude='.venv' \
  --exclude='*.db' \
  --exclude='manifest.json' \
  --exclude='deploy/ecs/.env' \
  .
```
