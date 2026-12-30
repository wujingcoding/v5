# 05　谁在提问，允许看什么

## 先从登录跟到一条会话

打开 [auth.py](../backend/api/auth.py)。`register` 创建个人组织及 owner，使用 Argon2 存密码摘要。`issue` 生成随机令牌，在登录表存令牌摘要、用户 ID 和过期时间，将令牌通过 HttpOnly Cookie 返回。同一浏览器再次访问 `GET /api/me` 时，`current` 读取 Cookie 并查登录表。过期就返回 401。

FastAPI 看到 `user=Auth` 会先执行 `Depends(current)`，把认证后的用户交给业务函数。前端提问时只传 `conversation_id` 和 `message`。即便手动在表单加一个 tenant 字段，后端使用的租户仍由已登录身份给出。

## 两道不同的检查

1. [connection.require](../backend/database/connection.py) 给会话、消息、报告等应用资源加上租户和用户条件。无权访问和资源不存在都返回 404。
2. [query.allowed](../backend/warehouse/query.py) 对业务数据检查国家和品牌范围。这里的网点是共享的公共合成样本，区分客户访问能力的是授权清单。若改成客户私有事实表，还需给真实网点行和联接条件增加租户隔离，或使用分库。

|角色|可用范围|
|---|---|
|owner|分析获准数据、查看自己的 SQL 审计、创建本组织成员|
|analyst|分析获准数据、上传个人资料、保存记忆和生成报告|
|viewer|查看授权数据并对话，不能发布报告、写资料或创建成员|

## 亲自做一次权限实验

运行 `python -m stages 5.7 --demo`，打开 [v5_7.py](../stages/v5_7.py)。程序调用 `POST /api/members` 创建一个只允许 DE 和 MG 的观察员。切换账号后，访问原会话返回 404。查询法国被拒绝，查询德国成功，返回里没有 SQL。

手工实验可在本地网页注册 owner，再从同一地址打开 `/docs`。展开 `POST /api/members`，提交姓名、未用过的学习邮箱、10 至 128 位临时演示密码、`role=viewer`、`markets=["DE"]` 和 `brands=["MG"]`。成员管理只有 API。请使用合成身份。演示允许自助开通新的公共样本组织，真实系统接入前需要替换为受邀注册或企业身份系统，并补齐成员停用、权限调整与历史访问撤销。

**检查点**　页签刷新不会清空 Cookie。退出登录会删除服务端凭据，关闭网页不会删除这位用户的历史。
