# 阶纸 · 手工折屏铰纸弯曲谱归档

青槐装裱室由 5 人修整地方戏服展的手工折屏。试条员把纸铰在一次循环中的八个测点抄进保全簿，装裱师手算左右片差异，再把台账交给藏品库。手抄记录偶尔左右错置，不能凭峰值发现反复折弯的局部异常，续修时还可能覆盖前一版卷宗。

用服务登记折屏版次、纸族和左右试条，固定采样轴后做力谱非负分解。装裱师独立审签，藏品库按目录编号读取失败复样或正式卷宗。

## 快速启动

```sh
cp .env.example .env
docker compose up -d --build --wait
curl -fsS http://127.0.0.1:18427/health
curl -fsS http://127.0.0.1:18427/openapi.json
docker compose exec -T backend python -m scripts.seed_demo
```

| 用户名 | 演示密码 | 角色 |
|---|---|---|
| admin | admin-wangxu-demo | 装裱审签，登记参考谱，接收工作室记录 |
| operator | operator-wangxu-demo | 登记折屏与试条，提交两片配对重建 |
| viewer | viewer-wangxu-demo | 藏品库查阅原始测次、重建与卷宗 |

`POST /auth/login` 接收 JSON 用户名和密码，业务 API 读取返回的 Bearer JWT。首次运行导入同版左、右试条、两纸族各 14 条参考谱与各 3 条验谱留样，`SEED_DEMO=false` 用于关闭演示数据。新收参考谱不再直接入训，须经下方批次验谱流程启用后才进入现用谱。

## 一天的业务剧本

1. 9:00 试条员读取 `GET /screens` 的 `SCREEN-K17` 第 1 版。
2. 9:10 核对同版第 8 循环的 `K17-LEFT-08` 和 `K17-RIGHT-08`。
3. 9:30 用 `POST /screens/{edition_id}/studies` 提交成对试条，方向或循环不匹配时返回 409。
4. 9:40 在 `GET /bend-studies/{id}` 查看两基谱、权重、重建和 RMSE。
5. 10:00 局部残差过大的第 10 循环不能签发，装裱室将干净的成对第 8 循环写入 `ARCH-K17`。
6. 10:20 管理员发布卷宗。藏品库可以重读，而试条员只能开下一版再接收试条。

## 参考谱批次验谱

新收的纸族参考谱未经检验不参与拟合，避免收错一条拖偏重建。流程如下：

1. 管理员用 `POST /reference-holdouts` 单独登记该纸族的留样验谱；留样保存在独立表里，任何拟合都不会读取它，也不会进入参考集合。
2. `POST /reference-batches` 提交一批新收参考谱（同一纸族），批次以 `validating` 状态保存，其谱在启用前不进入现用谱。提交即排队一轮验谱作业。
3. 每轮验谱在同一作业内对**全部留样**拟合两次：一次用当前现用谱（旧谱），一次用现用谱并入本批（新谱），分别得到每条留样的基线与候选 RMSE，写入 `batch_holdout_errors`。
4. 只有每条留样的候选 RMSE 都不高于基线 RMSE（允许持平），批次才置 `passed`；任一条误差变大则 `rejected`，禁止启用。
5. `POST /reference-batches/{id}/enable` 由管理员一次性切换现用谱。启用前会复核验谱所基于的现用谱与留样集合指纹未变化；纸族级咨询锁保证同纸族两批不会并发交错切换。
6. 验谱期间收样和接单照常进行。重建在入队时快照接单当时的现用谱清单，待验批次不会混入；之后即便现用谱切换，已接单的研究仍按其快照谱重建。
7. 同纸族两批同时提交验谱时，若一批先启用，另一批的最新一轮会因现用谱指纹变化而 `fresh=false`，直接启用返回 409；调用 `POST /reference-batches/{id}/revalidate` 并入新版现用谱重验，通过后才能启用。
8. `GET /reference-batches/{id}` 返回批次状态、是否启用（`enabled`）、结果是否仍新鲜（`fresh`），以及最新一轮每条留样的新旧 RMSE；`GET /reference-holdouts` 与 `GET /reference-bend-profiles` 分别查看留样和现用/待验谱计数。

## 模型与目录

提交时锁定纸族参考样本清单，输出参考谱的 SHA-256。用至少 10 条、8 维的非负力谱训练 2 分量 NMF。固定随机种子 23，卷宗阈值为每一侧 RMSE 不超过 0.65，超过阈值保留原始数据和返回说明。试条与参考数据均为合成演示。

纸族与左右方向的约束位于 `backend/migrations/010_screen_editions.sql` 和 `backend/domain/schemas.py`。两级审签和版次冻结见 `backend/domain/dossiers.py` 与 `backend/domain/screen_registry.py`。批次验谱的状态机、留样误差比对与现用谱切换见 `backend/domain/reference_batches.py`、`reference_validation_repo.py` 与 `migrations/040_reference_validation.sql`。业务接口位于 `backend/domain`，JWT、事务、审计和任务进程位于 `backend/core`。

Nginx 网关端口 18427，FastAPI 直连 19427，PostgreSQL 端口 17927，Redis 提供 worker 心跳。Python 3.11 开发时可安装 `backend/requirements.txt`，从 backend 目录运行 `uvicorn main:app`，并设置 `DATABASE_URL`、`JWT_SECRET`、`PROJECT_ID` 与 `REDIS_URL`。Compose 环境变量与示例口令见 `.env.example`。项目采用 MIT 许可证。
