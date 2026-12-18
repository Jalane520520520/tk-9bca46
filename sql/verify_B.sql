/* 验证 B：只用一条只读 SELECT，在数据库里直接解出每个测点最新的 HDm、HDc、速度 RMS。
   在 Navicat 的 BONM 查询窗口整段运行。只读，不改任何数据。
   解法：SymCache 里第 N 个字节起的 4 个字节是一个小数（float32，低位在前），手工拆成符号、指数、尾数再算。
   位置（从 1 数起）：冲击脉冲 RPM 182、HDm 190、HDc 194；振动速度 RPM 178、速度 RMS 186。 */
;WITH m AS (
    SELECT MpktInt, AssignmentInt, DateTime, SymCache,
           ROW_NUMBER() OVER (PARTITION BY MpktInt, AssignmentInt ORDER BY DateTime DESC) AS rn
    FROM measva
    WHERE AssignmentInt IN (1, 2)
), f AS (
    SELECT m.MpktInt, m.AssignmentInt, m.DateTime, o.item,
           CAST(SUBSTRING(m.SymCache, o.pos,     1) AS bigint)
         + CAST(SUBSTRING(m.SymCache, o.pos + 1, 1) AS bigint) * 256
         + CAST(SUBSTRING(m.SymCache, o.pos + 2, 1) AS bigint) * 65536
         + CAST(SUBSTRING(m.SymCache, o.pos + 3, 1) AS bigint) * 16777216 AS u
    FROM m
    JOIN (VALUES (1, N'RPM', 182), (1, N'HDm', 190), (1, N'HDc', 194),
                 (2, N'RPM', 178), (2, N'速度RMS', 186)) AS o(a, item, pos)
      ON o.a = m.AssignmentInt
    WHERE m.rn = 1
)
SELECT LTRIM(RTRIM(p.MpNumber)) AS 测点, f.DateTime AS 测量时间, f.item AS 项目,
       CASE WHEN (f.u / 8388608) % 256 = 0 THEN 0.0
            ELSE (1 - 2 * (f.u / 2147483648))
                 * POWER(CAST(2 AS float), (f.u / 8388608) % 256 - 127)
                 * (1 + (f.u % 8388608) / 8388608.0)
       END AS 数值
FROM f
JOIN MPKT AS p ON p.MpIntno = f.MpktInt
ORDER BY 测点, f.AssignmentInt, 项目;
