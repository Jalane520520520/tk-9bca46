-- SPM 报告程序用的查询（只能是 SELECT / WITH，一段一条）。
-- 表和列来自 2026-10-08 在客户电脑上看到的 Condmaster Ruby 2022.7.2 的库（notes/db-findings.md）：
--   COMPREG（设备）、MPKT（测点）、MPKT_TECH（测量技术名称）、measva（测量值，数值打包在 SymCache 里，程序里解）。
-- 2026 版表结构不同时只改这个文件，不用重新打包程序。

-- name: databases
SELECT name FROM sys.databases WHERE database_id > 4 ORDER BY name

-- name: machines
SELECT REPLACE(CompNumber, ' ', '') AS machine_no, CompName AS machine_name FROM COMPREG ORDER BY CompNumber

-- name: unnamed_machines
-- 测点上有设备编号、有测量记录，但设备表（COMPREG）里没有这个编号（用户 12-15：要显示）。
SELECT DISTINCT REPLACE(p.MpCompno, ' ', '') AS machine_no FROM MPKT p
WHERE REPLACE(p.MpCompno, ' ', '') <> ''
  AND NOT EXISTS (SELECT 1 FROM COMPREG c WHERE REPLACE(c.CompNumber, ' ', '') = REPLACE(p.MpCompno, ' ', ''))
  AND p.MpIntno IN (SELECT MpktInt FROM measva UNION ALL SELECT MrMpIntno FROM MEASRES WHERE Alt1 IS NOT NULL)
ORDER BY machine_no

-- name: points
SELECT MpIntno AS point_id, REPLACE(MpNumber, ' ', '') AS point_no, MpName AS point_name
FROM MPKT WHERE REPLACE(MpCompno, ' ', '') = ? ORDER BY MpNumber

-- name: measurements
SELECT m.MpktInt AS point_id, m.AssignmentInt AS assignment, m.DateTime AS measured_at, m.SymCache AS symcache,
       t.TechName AS tech_name
FROM measva m
LEFT JOIN MPKT_TECH t ON t.MpktInt = m.MpktInt AND t.AssInt = m.AssignmentInt
  AND NOT EXISTS (SELECT 1 FROM MPKT_TECH u WHERE u.MpktInt = t.MpktInt AND u.AssInt = t.AssInt AND u.TechType < t.TechType)
WHERE m.MpktInt IN (SELECT MpIntno FROM MPKT WHERE REPLACE(MpCompno, ' ', '') = ?)

-- name: techniques
-- 只列 machines 和 unnamed_machines 里的设备的测点。
SELECT t.AssInt AS assignment, t.TechName AS tech_name FROM MPKT_TECH t
WHERE t.MpktInt IN (SELECT p.MpIntno FROM MPKT p WHERE REPLACE(p.MpCompno, ' ', '') IN (
    SELECT REPLACE(CompNumber, ' ', '') FROM COMPREG
    UNION ALL
    SELECT REPLACE(q.MpCompno, ' ', '') FROM MPKT q WHERE REPLACE(q.MpCompno, ' ', '') <> '' AND q.MpIntno IN (
        SELECT MpktInt FROM measva UNION ALL SELECT MrMpIntno FROM MEASRES WHERE Alt1 IS NOT NULL)))

-- name: measurement_catalog
-- elsewhere：序号 0 的技术（温度、转速这类）数值存在 MEASRES，不在 measva；有存过就不能说「无记录」。
SELECT t.AssInt AS assignment, t.TechName AS tech_name, m.SymCache AS symcache,
       CASE WHEN t.AssInt = 0 AND EXISTS (SELECT 1 FROM MEASRES r WHERE r.MrMpIntno = t.MpktInt)
            THEN 1 ELSE 0 END AS elsewhere
FROM MPKT_TECH t
OUTER APPLY (
    SELECT TOP 1 SymCache FROM measva
    WHERE MpktInt = t.MpktInt AND AssignmentInt = t.AssInt
    ORDER BY DateTime DESC, IntNo DESC
) m
WHERE t.MpktInt IN (SELECT p.MpIntno FROM MPKT p WHERE REPLACE(p.MpCompno, ' ', '') IN (
    SELECT REPLACE(CompNumber, ' ', '') FROM COMPREG
    UNION ALL
    SELECT REPLACE(q.MpCompno, ' ', '') FROM MPKT q WHERE REPLACE(q.MpCompno, ' ', '') <> '' AND q.MpIntno IN (
        SELECT MpktInt FROM measva UNION ALL SELECT MrMpIntno FROM MEASRES WHERE Alt1 IS NOT NULL)))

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
