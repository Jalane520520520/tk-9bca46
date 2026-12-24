# SPM vibration report (振动测量报告)

The app that reads vibration data from a Site's Condmaster Database and prints Reports for its Machines. On screen the Provider's words win; for things inside the Database, Condmaster's words win.

## Language

### People and places

**Provider (客户)**:
Our buyer. His company is a software provider that sells SPM's Condmaster to Clients; on this project he is the project manager and issues Certificates to them.
_Avoid_: 客户, 供应商, customer, supplier

**Client**:
A customer of the Provider whose plants run the app.
_Avoid_: 客户, end customer

**Site (现场)**:
One plant of a Client, where the app runs against that plant's Database.
_Avoid_: 工厂, plant, 客户

**Admin (管理员)**:
The person at a Site who connects the Database, sets Alarm values and creates accounts.

**Operator (操作员)**:
A person at a Site who only selects and prints Reports.
_Avoid_: user, 现场的人

**Trial account (试用账号)**:
An Operator account that ends a set number of days after its first login.

### Licensing

**PC code (机器码)**:
The identity of the computer the app is installed on, sent to the Provider to get a Certificate.
_Avoid_: machine code, 申请码

**Certificate (证书)**:
A signed file from the Provider, bound to one PC code and with an end date; without it the app does not start.
_Avoid_: licence, 授权

**Reset certificate (重设证书)**:
A signed file, bound to one PC code, that lets the Admin set a new password once.
_Avoid_: 重置码, 恢复码

### Test data

Three kinds, from most to least real. A ticket that says "the real Database" means the Live Database.

**Live Database (真实数据库)**:
The Client's own Condmaster Database, read live on their machine, read only (`tests/real_database.open_database()`).
_Avoid_: real data (without saying which)

**Recorded copy (记录副本)**:
Rows copied once from the Live Database and kept in the repo (`tests/fixtures`, `tests/real_export.py`). Real values, but not live: a copy cannot show what changed since. A test that falls back to it says so in its run.
_Avoid_: the real Database, fake

**Made-up data (编造数据)**:
A value no Live Database or Recorded copy holds, written by a person or an agent, such as a Machine named `泵&一` for an escaping test. Every made-up case is listed in the PR body under "Made-up cases", with why the real data lacks it.
_Avoid_: mock data, sample data

### Plant data

**Database (数据库)**:
One Condmaster database at a Site, such as SITEDB.

**Operators' Database (操作员数据库)**:
The one Database every Operator reads, chosen by the Admin (选定 on the page, or the Admin's own preview, generate or print) and kept across restarts. With several Databases and none chosen, or the chosen one gone, Operators get a message and no Report; the app never falls back to another Database.
_Avoid_: report db, default database, 默认数据库

**Machine (设备)**:
A machine in the plant, such as YM-7001 主齿轮箱.
_Avoid_: device, component, 机器

**Measuring point (测点)**:
One measuring position on a Machine, numbered like YM-7001-01.

**Point picture (测点图)**:
The photo on a Machine's first page in a Report; there is one per Machine, despite the name.

**Measuring technique (测量技术)**:
One of the three kinds of measurement a Database stores for a Measuring point: 冲击脉冲 (shock pulse), 振动 (vibration, shown as 振动速度 and 振动加速度) and 高清包络 (HD envelope). A Site's sensors decide which of them a Measuring point has; SPM itself files 高清包络 under vibration.
_Avoid_: calling an Item or an Assignment a technique

**Assignment**:
Condmaster's word for one configured measurement on a Measuring point, such as "100 阶次, 1600 线数，HDm/HDc"; it never appears on screen.
_Avoid_: 测量设置 as a screen word, setup

**Item**:
A kind of Reading that can be ticked, such as HDm or 速度 RMS. The screen labels the list 测量值（可勾选）.
_Avoid_: 测量技术

**Reading (测量值)**:
One number for one Measuring point, one Item and one time.
_Avoid_: 读数, 记录, 测量结果

**Unreadable item**:
An Item shown grey that cannot be ticked. It is one of two kinds, kept apart so faults are easy to trace: an Unsupported item or a No-record item.
_Avoid_: 需数据, 全灰

**Unsupported item (不支持)**:
An Item whose records exist in the Database but which the app cannot read yet.

**No-record item (无记录)**:
An Item for which the Database holds no record at all.

### Values (SPM's own names)

**HDm**:
The maximum shock pulse value of SPM HD, the main sign of bearing damage.

**HDc**:
The carpet value of SPM HD, the level of the many weaker pulses, a sign of lubrication condition.

**HDn**:
The unit HDm and HDc are shown in (normalised shock level); not a Reading.

**LR / HR**:
The two values of SPM's LR/HR technique: LR for the strong low-rate pulses, HR for the high-rate carpet.

**dBm / dBc**:
The maximum and carpet values of SPM's classic dBm/dBc shock pulse technique.

**HDrp**:
HD real peak, the one value of 高清包络: the true highest peak of the enveloped vibration signal, in dB.

**振动速度 (vibration velocity)**:
Vibration severity as velocity, mainly the RMS value in mm/s.

**振动加速度 (vibration acceleration)**:
Vibration as acceleration, in m/s², measured on its own Assignment of the same vibration technique.

### Reports

**Report (报告)**:
One Word or PDF file with one page group per Machine.

**Period (时间间隔)**:
The time a Report covers: either 只一条最新值 or a 时间段 from one date to another.

**Alarm value (报警值)**:
The 预警 and 停机 numbers an Admin types for an Item; a 正常 number is stored but not used.
_Avoid_: 限值, 报警线, threshold

**Warning mark (黄色小三角)**:
The triangle after a Reading at or above the lower of its 预警 and 停机 Alarm values.

**Quick report (常用报告)**:
A saved choice of Machines, Items, Period and decimals that prints in one click.
_Avoid_: 模板, template
