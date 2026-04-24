# Windows 网络问题排查标准操作流程 (SOP)

## 1. 目的
本标准操作流程旨在为技术支持人员及自动化Agent提供一套系统化的方法，用于诊断和解决Windows操作系统中的常见网络连接问题。通过分步骤的命令行检查、日志分析和修复操作，快速定位故障点并恢复网络连通性。

## 2. 适用范围
- Windows 10 / Windows 11
- Windows Server 2016 / 2019 / 2022

## 3. 前置条件
- 拥有本地管理员权限（部分命令需要以**管理员身份**运行命令提示符或PowerShell）
- 已知目标IP地址、域名或服务端口（如适用）
- 已记录故障现象（例如：无法上网、特定网站打不开、内网连接超时等）

## 4. 排查步骤

### 4.1 快速状态检查
以**管理员身份**打开命令提示符 (cmd) 或 PowerShell，执行以下基础命令，快速确认网络配置和链路状态。

```cmd
:: 查看所有网络适配器的IP地址、子网掩码和默认网关
ipconfig /all

:: 检查ARP缓存和本地路由表
arp -a
route print
```

### 4.2 网络层连通性测试 (ICMP)

```cmd
:: 测试本地回环地址，确认TCP/IP协议栈工作正常
ping 127.0.0.1

:: 测试本机实际IP（以192.168.1.100为例）
ping 192.168.1.100

:: 测试默认网关（从ipconfig中获取）
ping <默认网关IP>

:: 测试外部公网DNS（验证互联网连通性）
ping 8.8.8.8

:: 测试域名解析（若上一步成功但此步失败，问题可能在DNS）
ping www.baidu.com
```

> **判断标准**：  
> - 连续4次超时或丢包率100% → 网络不通或防火墙拦截  
> - 丢包率>5%或延迟剧烈波动 → 链路质量差或拥塞  

### 4.3 路由追踪 (tracert)
当`ping`某目标IP成功但访问慢，或`ping`失败时，追踪经过的路由节点。

```cmd
:: 追踪到目标域名或IP经过的每一跳
tracert -d 8.8.8.8   :: -d 参数禁止将IP解析为域名，加速执行
```

> **分析**：观察哪一跳出现 `* * *` 或延迟激增，可定位问题所在网段。

### 4.4 DNS解析检查
若`ping`公网IP成功但域名不通，或访问网站提示“无法解析”，需排查DNS。

```cmd
:: 查看当前系统使用的DNS服务器
ipconfig /all | findstr "DNS"

:: 使用nslookup手工解析域名
nslookup www.baidu.com
nslookup www.baidu.com 8.8.8.8   :: 指定使用外部DNS解析，对比结果

:: 清除本地DNS缓存（解决因缓存错误导致的解析异常）
ipconfig /flushdns
```

### 4.5 端口与服务可达性 (TCP/UDP)
某些场景下ICMP被阻断，但服务正常（例如Web、SSH）。需测试特定端口是否开放。

**方法一：使用Telnet（需先在“启用或关闭Windows功能”中安装）**
```cmd
telnet <目标IP> <端口号>
```
> 若屏幕变黑无报错，表示端口开放；若显示“无法打开到主机的连接”，则端口不通或被防火墙拒绝。

**方法二：使用PowerShell的Test-NetConnection（推荐，无需安装）**
```powershell
Test-NetConnection -ComputerName www.example.com -Port 443
Test-NetConnection -ComputerName 192.168.1.10 -Port 3389
```

### 4.6 本地防火墙与端口监听检查

```cmd
:: 查看Windows Defender防火墙当前状态（启用/禁用）
netsh advfirewall show allprofiles

:: 列出本机正在监听的TCP/UDP端口及对应的进程PID
netstat -ano

:: 过滤特定端口（例如查找占用8080的进程）
netstat -ano | findstr :8080

:: 根据PID在任务管理器中查找进程，或使用tasklist
tasklist | findstr <PID>
```

### 4.7 重置网络堆栈 (解决“无网络访问权限”、IP获取失败等问题)
以**管理员身份**运行以下命令序列，完成后**必须重启计算机**。

```cmd
:: 释放当前IP地址
ipconfig /release

:: 重新获取IP地址（DHCP）
ipconfig /renew

:: 重置Winsock目录（清除LSP链异常）
netsh winsock reset

:: 重置TCP/IP协议栈到原始状态
netsh int ip reset

:: 清除ARP缓存
arp -d *

:: 重启DNS客户端服务（可选）
net stop dnscache && net start dnscache
```

### 4.8 高级诊断：抓包分析 (用于复杂问题)
当常规手段无法定位时，使用Windows内置的`netsh trace`或安装**Microsoft Network Monitor** / **Wireshark**。

```cmd
:: 开始网络抓包（保存到c:\temp\netcapture.etl）
netsh trace start capture=yes persistent=yes tracefile=c:\temp\netcapture.etl

:: 复现故障操作（如刷新网页、执行ping）

:: 停止抓包
netsh trace stop
```
抓包文件可用**Microsoft Message Analyzer**（已停更，建议改用Wireshark）或`etl2pcapng`工具转换分析。

## 5. 常见问题快速诊断表

| 故障现象 | 可能原因 | 快速命令/操作 |
|---------|----------|----------------|
| 本地连接显示“未识别的网络”，无有效IP | DHCP服务未启动或路由器DHCP故障 | `ipconfig /release && ipconfig /renew`；检查`services.msc`中`DHCP Client`服务状态 |
| ping IP通但浏览器无法上网 | DNS故障、代理设置错误、浏览器配置 | `ipconfig /flushdns`；`netsh winhttp reset proxy`；检查IE设置中的代理 |
| 能上QQ但打不开网页 | DNS解析问题 | 检查`nslookup`；更换DNS为114.114.114.114或8.8.8.8 |
| tracert在某一跳后全部超时 | 该节点防火墙禁止ICMP响应，但数据仍可能正常转发 | 继续用`Test-NetConnection`测试目标端口 |
| 访问特定IP的端口不通 | Windows防火墙入站规则阻止、目标服务未启动 | `netstat -ano`检查目标端口是否监听；`wf.msc`添加入站规则 |
| 频繁断线或高延迟 | 无线信号干扰、网线故障、ARP欺骗 | `ping -t 网关IP`持续观察；`arp -a`检查网关MAC是否变化；更换网线/信道 |

## 6. 修复操作参考

### 6.1 重置Winsock和TCP/IP (一键脚本)
将以下内容保存为`reset_network.bat`，右键以管理员身份运行，完成后重启。
```batch
@echo off
echo 正在重置网络组件...
netsh winsock reset
netsh int ip reset
ipconfig /release
ipconfig /renew
ipconfig /flushdns
arp -d *
echo 完成！请重启计算机。
pause
```

### 6.2 手动指定静态IP (当DHCP失效时)
```cmd
:: 设置静态IP（以管理员身份）
netsh interface ip set address "以太网" static 192.168.1.100 255.255.255.0 192.168.1.1 1
:: 设置DNS
netsh interface ip set dns "以太网" static 8.8.8.8
:: 恢复DHCP
netsh interface ip set address "以太网" dhcp
```

## 7. 相关链接与参考资料
- [Microsoft Docs: Windows 网络命令](https://docs.microsoft.com/en-us/windows-server/networking/windows-commands/)
- [Wireshark 官方下载](https://www.wireshark.org/download.html)
- [Test-NetConnection 文档](https://docs.microsoft.com/en-us/powershell/module/nettcpip/test-netconnection)
- [常见TCP/UDP端口列表](https://en.wikipedia.org/wiki/List_of_TCP_and_UDP_port_numbers)

## 8. 排查结论记录模板
```
【故障简述】
【排查时间】
【执行步骤及命令输出摘要】
【根因分析】
【解决操作】
【验证结果】
【附件】（抓包文件、截图等）
```

---

> **注**：Agent在执行上述命令时，请逐条检查输出结果，若发现异常（如“请求超时”、“找不到主机”、“访问被拒绝”），应立即暂停流程并按照相应分支的修复操作处理。对于生产环境，谨慎执行`netsh int ip reset`等重置类命令，并提前告知用户可能引起短暂断网。

