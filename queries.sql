-- SPM 报告程序用的查询（只能是 SELECT / WITH，一段一条）。
-- 表和列来自 2026-10-08 在客户电脑上看到的 Condmaster Ruby 2022.7.2 的库（notes/db-findings.md）：
--   COMPREG（设备）、MPKT（测点）、MPKT_TECH（测量技术名称）、measva（测量值，数值打包在 SymCache 里，程序里解）。
--   MR_OLD3（旧测量值）：Condmaster 把较早的记录从 measva 搬到这里，SymCache 格式一样。有的库没有这张表，
--   所以写到 MR_OLD3 的地方要单独占一行：库里没有时，程序把这些行去掉再查。
-- 2026 版表结构不同时只改这个文件，不用重新打包程序。

-- name: databases
SELECT name FROM sys.databases WHERE database_id > 4 ORDER BY name

-- name: old_table
SELECT OBJECT_ID('MR_OLD3') AS id

-- name: machines
SELECT REPLACE(CompNumber, ' ', '') AS machine_no, CompName AS machine_name FROM COMPREG ORDER BY CompNumber

-- name: unnamed_machines
-- 测点上有设备编号、有测量记录，但设备表（COMPREG）里没有这个编号（用户 12-15：要显示）。
SELECT DISTINCT REPLACE(p.MpCompno, ' ', '') AS machine_no FROM MPKT p
WHERE REPLACE(p.MpCompno, ' ', '') <> ''
  AND NOT EXISTS (SELECT 1 FROM COMPREG c WHERE REPLACE(c.CompNumber, ' ', '') = REPLACE(p.MpCompno, ' ', ''))
  AND p.MpIntno IN (SELECT MpktInt FROM measva
    UNION ALL SELECT MpktInt FROM MR_OLD3
    UNION ALL SELECT MrMpIntno FROM MEASRES WHERE Alt1 IS NOT NULL OR dBm_dBc IS NOT NULL)
ORDER BY machine_no

-- name: points
SELECT MpIntno AS point_id, REPLACE(MpNumber, ' ', '') AS point_no, MpName AS point_name
FROM MPKT WHERE REPLACE(MpCompno, ' ', '') = ? ORDER BY MpNumber

-- name: measurements
WITH readings AS (SELECT MpktInt, AssignmentInt, DateTime, SymCache FROM measva
UNION ALL SELECT MpktInt, AssInt, StartDT, SymCache FROM MR_OLD3
)
SELECT m.MpktInt AS point_id, m.AssignmentInt AS assignment, m.DateTime AS measured_at, m.SymCache AS symcache,
       t.TechName AS tech_name
FROM readings m
LEFT JOIN MPKT_TECH t ON t.MpktInt = m.MpktInt AND t.AssInt = m.AssignmentInt
  AND NOT EXISTS (SELECT 1 FROM MPKT_TECH u WHERE u.MpktInt = t.MpktInt AND u.AssInt = t.AssInt AND u.TechType < t.TechType)
WHERE m.MpktInt IN (SELECT MpIntno FROM MPKT WHERE REPLACE(MpCompno, ' ', '') = ?)

-- name: measurements_between
WITH readings AS (SELECT MpktInt, AssignmentInt, DateTime, SymCache FROM measva
UNION ALL SELECT MpktInt, AssInt, StartDT, SymCache FROM MR_OLD3
)
SELECT m.MpktInt AS point_id, m.AssignmentInt AS assignment, m.DateTime AS measured_at, m.SymCache AS symcache,
       t.TechName AS tech_name
FROM readings m
LEFT JOIN MPKT_TECH t ON t.MpktInt = m.MpktInt AND t.AssInt = m.AssignmentInt
  AND NOT EXISTS (SELECT 1 FROM MPKT_TECH u WHERE u.MpktInt = t.MpktInt AND u.AssInt = t.AssInt AND u.TechType < t.TechType)
WHERE m.MpktInt IN (SELECT MpIntno FROM MPKT WHERE REPLACE(MpCompno, ' ', '') = ?)
  AND m.DateTime >= ? AND m.DateTime < ?

-- name: measurements_newest
-- 每个测点、每个技术序号最新的一条。
WITH readings AS (SELECT MpktInt, AssignmentInt, DateTime, SymCache FROM measva
UNION ALL SELECT MpktInt, AssInt, StartDT, SymCache FROM MR_OLD3
)
SELECT m.MpktInt AS point_id, m.AssignmentInt AS assignment, m.DateTime AS measured_at, m.SymCache AS symcache,
       t.TechName AS tech_name
FROM readings m
JOIN (SELECT MpktInt, AssignmentInt, MAX(DateTime) AS newest FROM readings
      WHERE MpktInt IN (SELECT MpIntno FROM MPKT WHERE REPLACE(MpCompno, ' ', '') = ?)
      GROUP BY MpktInt, AssignmentInt) n
  ON n.MpktInt = m.MpktInt AND n.AssignmentInt = m.AssignmentInt AND n.newest = m.DateTime
LEFT JOIN MPKT_TECH t ON t.MpktInt = m.MpktInt AND t.AssInt = m.AssignmentInt
  AND NOT EXISTS (SELECT 1 FROM MPKT_TECH u WHERE u.MpktInt = t.MpktInt AND u.AssInt = t.AssInt AND u.TechType < t.TechType)

-- name: techniques
-- 只列 machines 和 unnamed_machines 里的设备的测点。
SELECT t.AssInt AS assignment, t.TechName AS tech_name FROM MPKT_TECH t
WHERE t.MpktInt IN (SELECT p.MpIntno FROM MPKT p WHERE REPLACE(p.MpCompno, ' ', '') IN (
    SELECT REPLACE(CompNumber, ' ', '') FROM COMPREG
    UNION ALL
    SELECT REPLACE(q.MpCompno, ' ', '') FROM MPKT q WHERE REPLACE(q.MpCompno, ' ', '') <> '' AND q.MpIntno IN (
        SELECT MpktInt FROM measva
        UNION ALL SELECT MpktInt FROM MR_OLD3
        UNION ALL SELECT MrMpIntno FROM MEASRES WHERE Alt1 IS NOT NULL OR dBm_dBc IS NOT NULL)))

-- name: measurement_catalog
-- 每个测点、每个技术序号最新的一条；里面缺的值再用 older_records 找。
-- elsewhere：有记录但没有 SymCache，或者序号 0 的技术（温度、转速这类）数值存在 MEASRES；有存过就不能说「无记录」。
WITH readings AS (SELECT MpktInt, AssignmentInt, DateTime, SymCache FROM measva
UNION ALL SELECT MpktInt, AssInt, StartDT, SymCache FROM MR_OLD3
)
SELECT t.AssInt AS assignment, t.TechName AS tech_name, m.SymCache AS symcache,
       CASE WHEN m.MpktInt IS NOT NULL
              OR t.AssInt = 0 AND EXISTS (SELECT 1 FROM MEASRES r WHERE r.MrMpIntno = t.MpktInt)
            THEN 1 ELSE 0 END AS elsewhere
FROM MPKT_TECH t
LEFT JOIN (
    SELECT r.MpktInt, r.AssignmentInt, r.SymCache FROM readings r
    JOIN (SELECT MpktInt, AssignmentInt, MAX(DateTime) AS newest FROM readings GROUP BY MpktInt, AssignmentInt) n
      ON n.MpktInt = r.MpktInt AND n.AssignmentInt = r.AssignmentInt AND n.newest = r.DateTime
) m ON m.MpktInt = t.MpktInt AND m.AssignmentInt = t.AssInt
WHERE t.MpktInt IN (SELECT p.MpIntno FROM MPKT p WHERE REPLACE(p.MpCompno, ' ', '') IN (
    SELECT REPLACE(CompNumber, ' ', '') FROM COMPREG
    UNION ALL
    SELECT REPLACE(q.MpCompno, ' ', '') FROM MPKT q WHERE REPLACE(q.MpCompno, ' ', '') <> '' AND q.MpIntno IN (
        SELECT MpktInt FROM measva
        UNION ALL SELECT MpktInt FROM MR_OLD3
        UNION ALL SELECT MrMpIntno FROM MEASRES WHERE Alt1 IS NOT NULL OR dBm_dBc IS NOT NULL)))

-- name: untitled_records
-- 每个测点、每个技术序号最新的一条，MPKT_TECH 里没有这一行的（LR/HR 这类 Condmaster 只写在 ONLINE_MPKT，12-16 FSTG）。
-- 程序只用其中能读的类别 5 记录。
WITH readings AS (SELECT MpktInt, AssignmentInt, DateTime, SymCache FROM measva
UNION ALL SELECT MpktInt, AssInt, StartDT, SymCache FROM MR_OLD3
)
SELECT r.AssignmentInt AS assignment, r.SymCache AS symcache
FROM readings r
JOIN (SELECT MpktInt, AssignmentInt, MAX(DateTime) AS newest FROM readings GROUP BY MpktInt, AssignmentInt) n
  ON n.MpktInt = r.MpktInt AND n.AssignmentInt = r.AssignmentInt AND n.newest = r.DateTime
WHERE NOT EXISTS (SELECT 1 FROM MPKT_TECH t WHERE t.MpktInt = r.MpktInt AND t.AssInt = r.AssignmentInt)
  AND r.MpktInt IN (SELECT p.MpIntno FROM MPKT p WHERE REPLACE(p.MpCompno, ' ', '') IN (
    SELECT REPLACE(CompNumber, ' ', '') FROM COMPREG
    UNION ALL
    SELECT REPLACE(q.MpCompno, ' ', '') FROM MPKT q WHERE REPLACE(q.MpCompno, ' ', '') <> '' AND q.MpIntno IN (
        SELECT MpktInt FROM measva
        UNION ALL SELECT MpktInt FROM MR_OLD3
        UNION ALL SELECT MrMpIntno FROM MEASRES WHERE Alt1 IS NOT NULL OR dBm_dBc IS NOT NULL)))

-- name: older_records
WITH readings AS (SELECT MpktInt, AssignmentInt, DateTime, SymCache FROM measva
UNION ALL SELECT MpktInt, AssInt, StartDT, SymCache FROM MR_OLD3
)
SELECT t.AssInt AS assignment, t.TechName AS tech_name, m.SymCache AS symcache
FROM readings m
JOIN MPKT_TECH t ON t.MpktInt = m.MpktInt AND t.AssInt = m.AssignmentInt
WHERE t.AssInt = ? AND LTRIM(RTRIM(t.TechName)) = ?
  AND m.MpktInt IN (SELECT MpIntno FROM MPKT WHERE REPLACE(MpCompno, ' ', '') <> '')

-- name: records_on_day
-- 一天里所有测点的记录，用来看采集单元日志里的结果是不是这个库的（spm_report/sources/unit_log.py）。
WITH readings AS (SELECT MpktInt, AssignmentInt, DateTime, SymCache FROM measva
UNION ALL SELECT MpktInt, AssInt, StartDT, SymCache FROM MR_OLD3
)
SELECT m.MpktInt AS point_id, m.AssignmentInt AS assignment, m.DateTime AS measured_at, m.SymCache AS symcache,
       t.TechName AS tech_name
FROM readings m
JOIN MPKT_TECH t ON t.MpktInt = m.MpktInt AND t.AssInt = m.AssignmentInt
WHERE m.DateTime >= ? AND m.DateTime < ?

-- name: user_techniques
-- 用户自定义的值（TechType 9，如 轴承温度）：名称和单位在测点设置 MpData 里，数值在 MEASRES.Alt1。
-- 一个测点配了两个自定义值时分不清 Alt1 是哪一个，不列。
SELECT t.MpktInt AS point_id, t.TechName AS tech_name, k.MpData AS point_data
FROM MPKT_TECH t JOIN MPKT k ON k.MpIntno = t.MpktInt
WHERE t.AssInt = 0 AND t.TechType = 9
  AND (SELECT COUNT(*) FROM MPKT_TECH u WHERE u.MpktInt = t.MpktInt AND u.TechType = 9) = 1
  AND EXISTS (SELECT 1 FROM MEASRES r WHERE r.MrMpIntno = t.MpktInt AND r.Alt1 IS NOT NULL)
  AND REPLACE(k.MpCompno, ' ', '') <> ''

-- name: user_values
SELECT r.MrMpIntno AS point_id, r.MrDateTime AS measured_at, r.Alt1 AS value
FROM MEASRES r
WHERE r.Alt1 IS NOT NULL AND r.MrMpIntno IN (SELECT MpIntno FROM MPKT WHERE REPLACE(MpCompno, ' ', '') = ?)

-- name: handheld_values
-- 手持仪器（或手输）测的冲击脉冲：dBm、dBc 打包存在 MEASRES.dBm_dBc（dBc * 256 + dBm），不在 measva，没有 SymCache。
-- 没测是 NULL，不是 0（两个客户库 390 条都是 NULL）。程序里解，解不了的行不用（spm_report/decode.py unpack_dbm_dbc）。
SELECT r.MrMpIntno AS point_id, r.MrDateTime AS measured_at, r.dBm_dBc AS packed
FROM MEASRES r
WHERE r.dBm_dBc IS NOT NULL AND r.MrMpIntno IN (SELECT MpIntno FROM MPKT WHERE REPLACE(MpCompno, ' ', '') = ?)

-- name: handheld_catalog
-- 库里存过哪些 dBm_dBc（不重复），只看有设备编号的测点；有一个能解的，dBm、dBc 才可以勾。
SELECT DISTINCT r.dBm_dBc AS packed FROM MEASRES r
WHERE r.dBm_dBc IS NOT NULL
  AND r.MrMpIntno IN (SELECT MpIntno FROM MPKT WHERE REPLACE(MpCompno, ' ', '') <> '')
