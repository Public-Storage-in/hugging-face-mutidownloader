# 火山引擎 ECS + FSX 部署

本方案不制作 Docker 镜像。每台 ECS 直接安装 Python、Ray、项目依赖和 FSX 客户端。所有节点把同一个 TOS 桶目录挂载到相同的本地路径，Worker 下载后直接写入 FSX 挂载目录。

柔佛配置：

```text
Region: ap-southeast-1
FSX Endpoint: https://tos-ap-southeast-1.ivolces.com
```

FSX 使用 TOS Endpoint，不使用 `tos-s3-*` Endpoint。

## 节点和目录

- 1 台 Head ECS：运行 Ray Head、Manifest 生成和 Driver。
- 2 台或更多 Worker ECS：运行 Ray Worker。
- 当前目标规格为 Head 8 GiB，Worker 16 vCPU、32 GiB。
- 所有节点的 `FSX_MOUNT_POINT` 必须相同，例如 `/mnt/hf-dataset`。
- 每台 Worker 的 Hugging Face 缓存和临时目录使用本地 SSD/NVMe，不放在 FSX。
- Head 和 Worker 之间通过私网通信。安全组放通 Head `6379`、`10001`，以及 Ray 节点通信所需端口，不要暴露公网。

## 准备配置

在每台 ECS 上把项目解压到相同目录：

```bash
cd /opt
tar -xzf hf-ray-downloader-ecs.tar.gz
cd /opt/hf-ray-downloader
cp deploy/ecs/.env.example deploy/ecs/.env
vi deploy/ecs/.env
```

每台机器的 `HEAD_PRIVATE_IP` 相同。Worker 还要填写本机的 `WORKER_PRIVATE_IP`。`FSX_MOUNT_POINT`、`FSX_BUCKET`、`FSX_PREFIX` 和认证配置必须一致。

## 安装 FSX

在每台 ECS 执行：

```bash
sudo deploy/ecs/install-fsx.sh
```

脚本会根据 `x86_64` 或 `ARM64` 下载对应 FSX 客户端并安装。FSX 官方客户端安装在 `/opt/fsx`，请确保系统盘空间充足。

推荐给 ECS 绑定 IAM 实例角色，并在 `.env` 填写角色 TRN：

```bash
FSX_AUTH_ROLE_TRN=trn:iam::<ACCOUNT_ID>:role/<ROLE_NAME>
```

角色至少需要 FSX 挂载和写入目标桶所需的 `ListBucket`、`HeadBucket`、`GetObject`、`PutObject`、`AbortMultipartUpload` 权限。若使用 SSE-KMS，还需要对应 KMS 权限。

也可以使用 AK/SK 凭据文件。凭据文件必须是 JSON，内容格式如下，并且只能由 root 读取：

```json
{
  "VOLC_ACCESSKEY": "your-ak",
  "VOLC_SECRETKEY": "your-sk",
  "VOLC_SECURITY_TOKEN": "optional-sts-token"
}
```

然后设置：

```bash
FSX_CREDENTIAL_FILE=/root/.config/tos/credential.json
```

## 挂载 FSX

在每台 ECS 执行：

```bash
sudo deploy/ecs/mount-fsx.sh
deploy/ecs/verify-fsx.sh
```

脚本实际执行的挂载形式等价于：

```bash
sudo mount -t fsx \
  /tos/<bucket>:/<prefix> \
  /mnt/hf-dataset \
  -o region="ap-southeast-1",\
endpoint="https://tos-ap-southeast-1.ivolces.com",\
compatible_mode=true,tos_allow_delete,\
tos_auth_role_trn="<role-trn>",\
tos_auth_type=IMDS,\
no_writeback_cache
```

确认所有节点执行 `df -h /mnt/hf-dataset` 都能看到挂载点后，再启动 Ray。FSX 挂载点不应由多个业务随意删除或写入。

## 安装项目依赖

在每台 ECS 执行：

```bash
deploy/ecs/install-deps.sh
```

脚本会在 `/opt/hf-ray-downloader/.venv` 创建虚拟环境，并安装 `pyproject.toml` 中的依赖。没有公网 Python 包源时，请先配置企业 PyPI 镜像。

## 启动 Ray

在 Head ECS 执行：

```bash
deploy/ecs/start-head.sh
```

脚本只有在进程存活且 `ray status` 能连接 Head 后才会打印成功。

在每台 Worker ECS 执行：

```bash
WORKER_CPUS=16 deploy/ecs/start-worker.sh
```

脚本会确认 Worker 私网 IP 已出现在 Head 的 Ray 节点列表中；如果启动失败，会返回非零状态并打印日志尾部。

查看集群：

```bash
source /opt/hf-ray-downloader/.venv/bin/activate
# 在 Head ECS 上查询本机 Ray 集群
ray status --address=auto

# 在 Worker ECS 或其他机器上查询 Head
ray status --address=10.0.0.10:6379
```

## 生成 Manifest 和下载

只在 Head ECS 执行：

```bash
cp deploy/ecs/config.example.yaml /data/hf-ray-downloader/config.yaml
vi /data/hf-ray-downloader/config.yaml

deploy/ecs/run-manifest.sh /data/hf-ray-downloader/config.yaml
deploy/ecs/run-download.sh /data/hf-ray-downloader/config.yaml
```

下载过程中只在 Head ECS 的终端显示实时进度，包括完成数、成功数、失败数、已耗时和预计剩余时间。任务结束后会输出 JSON 汇总，详细结果写入 `/data/hf-ray-downloader/reports`。

`config.example.yaml` 使用 `storage.type: local`，目标目录是：

```text
/mnt/hf-dataset
```

由于 `.env` 中的 `FSX_PREFIX` 已经把挂载范围限制到
`huggingface/org/dataset`，这个目录实际对应 TOS 桶内的该 prefix。下载结果会通过普通文件写入直接落到 TOS。

下载完成后，报告位于：

```text
/data/hf-ray-downloader/reports/success-list.json
/data/hf-ray-downloader/reports/failed-list.json
/data/hf-ray-downloader/reports/failure-reasons.json
/data/hf-ray-downloader/reports/summary.json
```

恢复任务时复用原来的 `manifest.json`，不要重新按 `main` 生成 Manifest。停止 Ray：

```bash
deploy/ecs/stop-ray.sh
```

## 脚本清单

- `install-fsx.sh`：安装 FSX 客户端。
- `mount-fsx.sh`：挂载 TOS 桶目录。
- `verify-fsx.sh`：验证 FSX 读写。
- `install-deps.sh`：创建 Python 虚拟环境并安装项目。
- `start-head.sh`：启动 Ray Head。
- `start-worker.sh`：启动 Ray Worker。
- `run-manifest.sh`：生成固定版本 Manifest。
- `run-download.sh`：运行分布式下载。
- `stop-ray.sh`：停止 Ray。
