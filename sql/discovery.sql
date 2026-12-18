/* =====================================================================
   客户 SPM 数据库排查：2026-10-08 14:00（Navicat 用）
   ---------------------------------------------------------------------
   安全规则（先读）：
   1. 只在 Navicat 的「新建查询」窗口里跑。选中一段，再点「运行已选择的」。
   2. 不要打开表格视图直接改单元格。
   3. 除了第 2 段（方法 3 的临时记录，需客户在群里同意）以外，全部是只读 SELECT。
   4. 不要把账号、密码、向日葵码贴到任何地方。
   ===================================================================== */

-- 第 0 段：本窗口所有查询都不加锁，不影响 SPM 正在写入
SET TRANSACTION ISOLATION LEVEL READ UNCOMMITTED;


/* =====================================================================
   第 1 段：基本信息（只读）
   ===================================================================== */

-- 1.1 版本、账号、权限（「能建记录」=1 才能做第 2 段）
SELECT @@SERVERNAME AS 服务器,
       @@VERSION    AS 版本,
       DB_NAME()    AS 当前库,
       SUSER_SNAME() AS 账号,
       IS_SRVROLEMEMBER('sysadmin') AS 是管理员,
       HAS_PERMS_BY_NAME(NULL, NULL, 'ALTER ANY EVENT SESSION') AS 能建记录,
       HAS_PERMS_BY_NAME(NULL, NULL, 'VIEW SERVER STATE')       AS 能看状态;

-- 1.2 数据库列表
SELECT name AS 数据库, create_date AS 创建时间
FROM sys.databases ORDER BY name;

-- 1.3 现在连着数据库的程序（看 SPM 用什么程序名连接）
SELECT session_id, program_name AS 程序, host_name AS 电脑, login_name AS 账号,
       DB_NAME(database_id) AS 数据库
FROM sys.dm_exec_sessions
WHERE is_user_process = 1;


/* =====================================================================
   第 2 段：方法 3：录下 SPM 的查询（需客户同意）
   记录只存在内存里，不写文件，不改任何数据。
   顺序很重要：建立并开始 → 在 SPM 里操作 → 先读结果 → 再停止并删除。
   （记录一停止，内存里的结果就没了，所以一定先读。）
   ===================================================================== */

-- 2.1 建立临时记录并开始（SQL Server 2012 及以上）
--     记录 SPM 发出的查询；Navicat 自己的查询尽量排除
CREATE EVENT SESSION [ais_spm_trace] ON SERVER
ADD EVENT sqlserver.sql_batch_completed (
    ACTION (sqlserver.client_app_name, sqlserver.database_name, sqlserver.session_id)
    WHERE (NOT sqlserver.like_i_sql_unicode_string(sqlserver.client_app_name, N'%Navicat%'))
),
ADD EVENT sqlserver.rpc_completed (
    ACTION (sqlserver.client_app_name, sqlserver.database_name, sqlserver.session_id)
    WHERE (NOT sqlserver.like_i_sql_unicode_string(sqlserver.client_app_name, N'%Navicat%'))
)
ADD TARGET package0.ring_buffer (SET max_events_limit = 5000, max_memory = 51200)
WITH (MAX_DISPATCH_LATENCY = 1 SECONDS, STARTUP_STATE = OFF);

ALTER EVENT SESSION [ais_spm_trace] ON SERVER STATE = START;

-- 2.2 现在请客户在 SPM 里操作（不用跑 SQL）：
--     a) 系统维护 → 测量结果 → 打开 H2-HD23-01，切一下「冲击脉冲」和「振动速度」标签
--     b) 关掉，再打开一次（防第一次不留记录）
--     c) 打开 H2-HD23-01 的频谱 / 时域波形窗口（第 2 页用）

-- 2.3 先读结果（记录还开着的时候读）
--     结果多的话：在 Navicat 结果上右键 → 导出为 CSV，存好发回来
;WITH t AS (
    SELECT CAST(xt.target_data AS xml) AS x
    FROM sys.dm_xe_session_targets xt
    JOIN sys.dm_xe_sessions s ON s.address = xt.event_session_address
    WHERE s.name = N'ais_spm_trace' AND xt.target_name = N'ring_buffer'
)
SELECT
    e.value('@timestamp', 'datetime2') AS 时间UTC,
    e.value('@name', 'nvarchar(60)')   AS 事件,
    e.value('(action[@name="client_app_name"]/value)[1]', 'nvarchar(200)') AS 程序,
    e.value('(action[@name="database_name"]/value)[1]',   'nvarchar(200)') AS 数据库,
    e.value('(data[@name="row_count"]/value)[1]', 'bigint') AS 行数,
    COALESCE(e.value('(data[@name="batch_text"]/value)[1]', 'nvarchar(max)'),
             e.value('(data[@name="statement"]/value)[1]',  'nvarchar(max)')) AS 查询
FROM t
CROSS APPLY t.x.nodes('/RingBufferTarget/event') AS n(e)
ORDER BY 时间UTC;

-- 2.4 停止并删除记录（读完马上做）
ALTER EVENT SESSION [ais_spm_trace] ON SERVER STATE = STOP;
DROP EVENT SESSION [ais_spm_trace] ON SERVER;

-- 2.5 确认已删除（应返回 0 行）
SELECT name FROM sys.server_event_sessions WHERE name = N'ais_spm_trace';

-- 2.6 如果 2.1 报错是因为版本是 SQL Server 2008：去掉两处 WHERE (...) 那一行再跑 2.1，其余步骤不变

-- 2.7 如果抓到的是「exec 存储过程名」：看存储过程的内容（只读）
-- SELECT OBJECT_DEFINITION(OBJECT_ID(N'dbo.<存储过程名>'));


/* =====================================================================
   第 3 段：核对（只读）
   把第 2 段抓到的、看起来是取测量结果的那条查询改成只查 H2-HD23-01，
   和测量结果窗口对比：2026/09/22 08:42:08，RPM 860，HDm -2，HDc -24。
   再对 1–2 个其他测点（例如 振动速度_水平）。
   ===================================================================== */

-- 3.1 「每个测点每种技术取最新一条」模板（表名、列名换成第 2 段找到的）
-- ;WITH r AS (
--     SELECT *, ROW_NUMBER() OVER (PARTITION BY <测点id列>, <技术id列> ORDER BY <时间列> DESC) AS rn
--     FROM <结果表>
--     WHERE <测点id列> = <H2-HD23-01 的 id>
-- )
-- SELECT * FROM r WHERE rn = 1;


/* =====================================================================
   第 4 段：整库结构导出（只读）。每个结果都右键 → 导出 CSV，发回来
   ===================================================================== */

-- 4.1 所有表的行数（大表在前）
SELECT SCHEMA_NAME(t.schema_id) + '.' + t.name AS 表, SUM(p.rows) AS 行数
FROM sys.tables t
JOIN sys.partitions p ON p.object_id = t.object_id AND p.index_id IN (0, 1)
GROUP BY t.schema_id, t.name
ORDER BY 行数 DESC;

-- 4.2 所有列
SELECT c.TABLE_SCHEMA, c.TABLE_NAME, c.ORDINAL_POSITION, c.COLUMN_NAME,
       c.DATA_TYPE, c.CHARACTER_MAXIMUM_LENGTH, c.IS_NULLABLE
FROM INFORMATION_SCHEMA.COLUMNS c
ORDER BY c.TABLE_SCHEMA, c.TABLE_NAME, c.ORDINAL_POSITION;

-- 4.3 表之间的关系（外键）
SELECT fk.name AS 关系,
       OBJECT_SCHEMA_NAME(fkc.parent_object_id) + '.' + OBJECT_NAME(fkc.parent_object_id) AS 子表,
       COL_NAME(fkc.parent_object_id, fkc.parent_column_id) AS 子列,
       OBJECT_SCHEMA_NAME(fkc.referenced_object_id) + '.' + OBJECT_NAME(fkc.referenced_object_id) AS 父表,
       COL_NAME(fkc.referenced_object_id, fkc.referenced_column_id) AS 父列
FROM sys.foreign_keys fk
JOIN sys.foreign_key_columns fkc ON fkc.constraint_object_id = fk.object_id
ORDER BY 子表;

-- 4.4 视图（厂家可能已有现成的结果视图）
SELECT SCHEMA_NAME(schema_id) + '.' + name AS 视图 FROM sys.views ORDER BY 1;

-- 4.5 二进制列（频谱 / 波形可能存在这里，第 2 页用；只记录，不解码）
SELECT TABLE_SCHEMA, TABLE_NAME, COLUMN_NAME, DATA_TYPE, CHARACTER_MAXIMUM_LENGTH
FROM INFORMATION_SCHEMA.COLUMNS
WHERE DATA_TYPE IN ('varbinary', 'binary', 'image')
ORDER BY TABLE_NAME;


/* =====================================================================
   第 5 段：备用方法 1：看最近执行过的查询（只读）
   只在方法 3 走不通时用。先在 SPM 里打开测量结果窗口（打开两次），再马上跑。
   ===================================================================== */

-- 5.1 最近执行过的 50 条查询
SELECT TOP 50
    qs.last_execution_time AS 最后执行,
    qs.execution_count     AS 次数,
    DB_NAME(st.dbid)       AS 数据库,
    SUBSTRING(st.text, qs.statement_start_offset / 2 + 1,
        (CASE qs.statement_end_offset WHEN -1 THEN DATALENGTH(st.text)
              ELSE qs.statement_end_offset END - qs.statement_start_offset) / 2 + 1) AS 查询
FROM sys.dm_exec_query_stats qs
CROSS APPLY sys.dm_exec_sql_text(qs.sql_handle) st
WHERE st.text NOT LIKE N'%dm_exec_query_stats%'
ORDER BY qs.last_execution_time DESC;

-- 5.2 最近执行过的存储过程
SELECT TOP 20
    ps.last_execution_time AS 最后执行,
    DB_NAME(ps.database_id) AS 数据库,
    OBJECT_NAME(ps.object_id, ps.database_id) AS 存储过程
FROM sys.dm_exec_procedure_stats ps
ORDER BY ps.last_execution_time DESC;


/* =====================================================================
   第 6 段：备用方法 2：用已知读数去搜（只读）
   用法：先跑「生成器」，把结果整列复制；新开一个查询窗口，
   第一行先写下面这句，再把复制的内容贴在它下面，整段运行：
       SELECT CAST(N'' AS nvarchar(400)) AS 命中, 0 AS 行数 WHERE 1 = 0
   （每行都以 UNION ALL 开头，不用手删任何东西。只显示有命中的列。）
   ===================================================================== */

-- 6.1 生成器：文本列里找测点编号 H2-HD23
SELECT 'UNION ALL SELECT N''' + c.TABLE_SCHEMA + '.' + c.TABLE_NAME + '.' + c.COLUMN_NAME
     + ''', COUNT(*) FROM [' + c.TABLE_SCHEMA + '].[' + c.TABLE_NAME + '] WHERE ['
     + c.COLUMN_NAME + '] LIKE N''%H2-HD23%'' HAVING COUNT(*) > 0'
FROM INFORMATION_SCHEMA.COLUMNS c
JOIN INFORMATION_SCHEMA.TABLES t
  ON t.TABLE_SCHEMA = c.TABLE_SCHEMA AND t.TABLE_NAME = c.TABLE_NAME AND t.TABLE_TYPE = 'BASE TABLE'
WHERE c.DATA_TYPE IN ('varchar', 'nvarchar', 'char', 'nchar', 'text', 'ntext');

-- 6.2 生成器：日期时间列，本地时间 08:42:08 和 UTC 00:42:08，各 ±1 秒
SELECT 'UNION ALL SELECT N''' + c.TABLE_SCHEMA + '.' + c.TABLE_NAME + '.' + c.COLUMN_NAME
     + ''', COUNT(*) FROM [' + c.TABLE_SCHEMA + '].[' + c.TABLE_NAME + '] WHERE (['
     + c.COLUMN_NAME + '] BETWEEN ''2026-09-22T08:42:07'' AND ''2026-09-22T08:42:09'' OR ['
     + c.COLUMN_NAME + '] BETWEEN ''2026-09-22T00:42:07'' AND ''2026-09-22T00:42:09'') HAVING COUNT(*) > 0'
FROM INFORMATION_SCHEMA.COLUMNS c
JOIN INFORMATION_SCHEMA.TABLES t
  ON t.TABLE_SCHEMA = c.TABLE_SCHEMA AND t.TABLE_NAME = c.TABLE_NAME AND t.TABLE_TYPE = 'BASE TABLE'
WHERE c.DATA_TYPE IN ('datetime', 'datetime2', 'smalldatetime', 'datetimeoffset');

-- 6.3 生成器：小数列里找 Delphi 日期（本地 46287.362593，UTC 46287.029259）
SELECT 'UNION ALL SELECT N''' + c.TABLE_SCHEMA + '.' + c.TABLE_NAME + '.' + c.COLUMN_NAME
     + ''', COUNT(*) FROM [' + c.TABLE_SCHEMA + '].[' + c.TABLE_NAME + '] WHERE (['
     + c.COLUMN_NAME + '] BETWEEN 46287.36258 AND 46287.36261 OR ['
     + c.COLUMN_NAME + '] BETWEEN 46287.02925 AND 46287.02927) HAVING COUNT(*) > 0'
FROM INFORMATION_SCHEMA.COLUMNS c
JOIN INFORMATION_SCHEMA.TABLES t
  ON t.TABLE_SCHEMA = c.TABLE_SCHEMA AND t.TABLE_NAME = c.TABLE_NAME AND t.TABLE_TYPE = 'BASE TABLE'
WHERE c.DATA_TYPE IN ('float', 'decimal', 'numeric');

-- 6.4 生成器：整数列里找时间
--     Unix 秒（本地当 UTC 1790066528 / 真 UTC 1790037728，±2）、Unix 毫秒、
--     日期 20260922、时间 84208、合并 20260922084208
SELECT 'UNION ALL SELECT N''' + c.TABLE_SCHEMA + '.' + c.TABLE_NAME + '.' + c.COLUMN_NAME
     + ''', COUNT(*) FROM [' + c.TABLE_SCHEMA + '].[' + c.TABLE_NAME + '] WHERE (['
     + c.COLUMN_NAME + '] BETWEEN 1790066526 AND 1790066530 OR ['
     + c.COLUMN_NAME + '] BETWEEN 1790037726 AND 1790037730 OR ['
     + c.COLUMN_NAME + '] BETWEEN 1790066526000 AND 1790066530000 OR ['
     + c.COLUMN_NAME + '] BETWEEN 1790037726000 AND 1790037730000 OR ['
     + c.COLUMN_NAME + '] IN (20260922, 84208, 20260922084208)) HAVING COUNT(*) > 0'
FROM INFORMATION_SCHEMA.COLUMNS c
JOIN INFORMATION_SCHEMA.TABLES t
  ON t.TABLE_SCHEMA = c.TABLE_SCHEMA AND t.TABLE_NAME = c.TABLE_NAME AND t.TABLE_TYPE = 'BASE TABLE'
WHERE c.DATA_TYPE IN ('int', 'bigint');

-- 6.5 确认数值：在候选表里看那个时间附近的行，找 860、-2、-24
-- SELECT TOP 20 * FROM <候选表> WHERE <时间列> BETWEEN <起> AND <止> ORDER BY <时间列> DESC;


/* =====================================================================
   第 7 段：会上要问客户的（不跑 SQL）
   [ ] 能不能开一个只读账号给报告程序用（db_datareader）
   [ ] 要 Word、PDF，还是都要
   [ ] 按单台设备出，还是一次出一批
   [ ] 装在哪几台电脑上；哪些现场是 2022 版、哪些是 2026 版
   [ ] SPM 授权里有没有官方 API / OPC UA 模块（帮助 → 关于 / 许可证）
   [ ] 能不能找 SPM 要数据库表结构
   [ ] 有时间的话，在 .rvf 里再试一次 M1.Status1.Text()
   ===================================================================== */
