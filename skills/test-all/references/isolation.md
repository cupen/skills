# 隔离方案（docker / podman）

验收环境的隔离底线：**只影响 tests 命名空间内的资源，动不到机器上任何既有环境**。容器化是默认形态；docker 与 podman 命令近乎同构，下文以 `docker` 书写，用 podman 时整体替换为 `podman` / `podman compose`。

## 隔离但同构

隔离的是资源，同构的是形态——验收结论要当上线依据（99% 通过即可上线），tests 环境必须尽量长得像生产：

- **派生优先**：仓库有生产部署定义（compose / Dockerfile / k8s 清单）→ 以它为底本派生 tests 版：同镜像、同拓扑、同配置结构，只改项目名、端口、卷、env 指向 `.env`。派生环境生产定义一变就跟着变，维护成本比手搓低。
- **版本同构**：依赖镜像 / 运行时版本 = 生产实际版本——钉死，不用 `latest`，也不自作主张升级。
- **部署形态同构**：生产容器化运行 → 服务本体在 tests 里也容器化跑同一镜像（同一 Dockerfile 构建）；生产是裸机二进制 → 默认宿主机跑 release 产物。生产无容器定义但确需容器化（CI 干净环境、系统依赖复杂）→ 用脚手架生成的 `tests/env/Dockerfile` 骨架：系统依赖层放前、产物层放后，**docker 层缓存天然实现"产物不变不重建"**；compose 里 app 服务用固定本地 tag（`tests-<repo>-app`）+ `pull_policy: never`，镜像缺失时 `compose up` 自动构建。形态与生产不一致时报告标注同构缺口。

不要因为「本机已有 dev 环境」就复用它——dev 环境的残留数据和状态会污染验收结果，验收环境必须每次从种子重建。

## 选型顺序

1. 仓库已有 compose 且注明容器引擎 → 沿用仓库约定。
2. `docker info` 通过 → `docker compose`（生态最成熟）。
3. `podman info` 通过 → `podman compose`（rootless 无守护进程，误伤面更小）；无 compose 子命令时先补 `podman-compose`，补不上退回上一档。
4. 都不可用 → 降级：宿主机直接跑产物 + 本地服务独立实例（独立端口 / 独立库名），报告标注「未容器化」，下列纪律同样适用。

## 隔离纪律（docker / podman / 降级通用）

- **命名空间**：compose 项目名固定 `tests-<repo>`（`compose -p tests-<repo>`），容器、网络、卷自动继承前缀；绝不加入既有 compose 项目，绝不复用既有容器 / 卷。
- **网络**：独立 bridge 网络；禁 `network_mode: host`（绕过端口隔离）。
- **端口**：映射走 tests 专属区间（如 18000–18100），起前逐端口探活，占用即换。
- **卷**：依赖数据一律命名卷（`tests-<repo>-db` 等），禁 bind mount 用户真实数据目录；拆除必须 `down -v`，种子靠脚本幂等重建，不靠残留数据。
- **凭据**：环境变量只从 `tests/env/.env` 注入；禁读 `.env`、`.env.production` 及本机 shell 可能导出的生产变量——防串生产。`.env` 提交前确认不含真实外部凭据。
- **资源**（可选）：compose 给依赖服务配 `mem_limit` / `cpus` 兜底，防把 CI 或本机打爆。

## compose 骨架

```yaml
name: tests-<repo>
networks:
  tests-net: {}
volumes:
  tests-<repo>-db: {}            # 命名卷必须在此声明，compose v2 不认未定义卷
services:
  db:
    image: postgres:17            # 版本钉死，不用 latest
    env_file: [.env]           # 凭据只从 .env 注入
    ports: ["18001:5432"]         # tests 专属端口区间
    volumes: ["tests-<repo>-db:/var/lib/postgresql/data"]
    healthcheck:
      test: ["CMD-SHELL", "pg_isready -U $${POSTGRES_USER}"]
      interval: 3s
      retries: 10
    networks: [tests-net]
```

- 镜像版本一律钉死且与生产一致：`latest` 带来不可复现的验收，版本漂移带来假同构。
- 每个依赖服务都配 healthcheck，run.py 的探活直接依赖它。
- **依赖一律容器化；服务本体的跑法跟生产形态走**（见「隔离但同构」）——骨架起步的项目默认宿主机跑 release 产物，不为此新写 Dockerfile；生产已有容器定义则必须容器化同镜像。
