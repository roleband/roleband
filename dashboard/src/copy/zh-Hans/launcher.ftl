# kind=sentence
launcher-upgrade = 使用 git pull 更新你的源代码文件夹，然后重试。
# kind=sentence
launcher-missing = 在你的源代码文件夹中运行一次 deploy/install.sh，然后重试。
# kind=sentence
launcher-invalid = 无法验证此安装。请重试。
# kind=button
launcher-retry = 重试
# kind=button
launcher-open = 打开 RoleBand
# kind=button
launcher-settings = 设置
# kind=button
launcher-setup = 设置 RoleBand…
# kind=button
launcher-quit = 退出
launcher-menu-edit = 编辑
launcher-menu-cut = 剪切
launcher-menu-copy = 拷贝
launcher-menu-paste = 粘贴
launcher-menu-select-all = 全选
launcher-menu-window = 窗口
launcher-menu-minimize = 最小化
launcher-menu-close = 关闭
# kind=status
launcher-not-scanned = 尚未扫描
# kind=label
launcher-last-scan = 上次扫描
# kind=label
launcher-coverage = 最旧的扫描
# kind=label
launcher-checked = 上次检查
# kind=button
launcher-continue = 继续
# kind=button
launcher-back = 返回
# kind=button
launcher-login-settings = 打开登录项
# kind=button
launcher-skip = 暂不设置
# kind=status
launcher-preview = 安装预览

# kind=button
launcher-later = 稍后设置
# kind=button
launcher-install-reveal = 在访达中显示
# kind=label
launcher-step-welcome = 欢迎
# kind=label
launcher-step-login = 登录时
# kind=label
launcher-step-done = 就绪
launcher-step-progress = 第 { $current } 步，共 { $total } 步：{ $name }
# kind=error
launcher-login-error = 无法更改登录设置。请重试。

# kind=heading
launcher-installer-title = 安装 RoleBand
# kind=sentence
launcher-installer-open = 打开安装后的应用以开始设置。
# kind=heading
launcher-installer-copy = 移入“应用程序”
# kind=heading
launcher-installer-first-open = 允许首次打开
# kind=sentence
launcher-installer-privacy = 打开 系统设置 › 隐私与安全性，然后向下滚动至“安全性”。
# kind=button
launcher-installer-security = 打开安全设置
# kind=link
launcher-installer-help = Apple 首次打开指南
# kind=aria
launcher-installer-language = 语言

# kind=button
launcher-scan-now = 立即扫描
# kind=button
launcher-scan-stop = 停止扫描
# kind=status
launcher-scan-sending = 正在发送请求…
# kind=status
launcher-scan-already-running = 扫描已在进行中
# kind=status
launcher-scan-stop-requested = 已请求停止
# kind=status
launcher-scan-not-running = 没有可停止的扫描
# kind=status
launcher-scan-state-changed = 扫描状态已更改。请查看当前状态。
# kind=status
launcher-scan-refused = 你的扫描请求被拒绝。打开雷达查看详情。
# kind=status
launcher-scan-unconfirmed = 无法确认你的请求。打开雷达查看状态。

# kind=button
launcher-pause-menu = 暂停扫描
# kind=button
launcher-pause-hour = 暂停 1 小时
# kind=button
launcher-pause-three-hours = 暂停 3 小时
# kind=button
launcher-pause-tomorrow = 暂停至明天
# kind=button
launcher-pause-resume = 恢复扫描
# kind=label
launcher-pause-until = 暂停至
# kind=sentence
launcher-pause-off = 计划扫描已关闭。
# kind=status
launcher-pause-loading = 正在检查扫描计划…
# kind=status
launcher-pause-unavailable = 无法读取扫描计划。请重试。
# kind=status
launcher-pause-confirmed = 计划扫描已暂停
# kind=status
launcher-pause-resumed = 已取消暂停
# kind=status
launcher-pause-state-changed = 扫描计划已更改。请查看后重试。
# kind=status
launcher-pause-refused = 你的扫描计划更改被拒绝。请打开设置查看详情。
# kind=status
launcher-pause-unconfirmed = 无法确认扫描计划更改。请打开设置进行检查。

# kind=button
launcher-engine-start = 启动
launcher-engine-stop = 停止
# kind=button
launcher-engine-diagnostics = 诊断
# kind=status
launcher-engine-running = 后台服务正在运行，但未响应。
    请重试。
# kind=status
launcher-engine-stopped = 后台服务已停止。
# kind=status
launcher-engine-unknown = 无法确认后台服务状态。请重试。
# kind=status
launcher-engine-unmatched = 后台服务与此安装不匹配。请检查安装后重试。
# kind=status
launcher-engine-requested = 已请求启动。
    正在等待响应。
# kind=status
launcher-engine-state-changed = 后台服务状态已更改。请检查后重试。
# kind=status
launcher-engine-refused = 无法开始扫描。
    请查看诊断后重试。
# kind=status
launcher-engine-unconfirmed = 无法确认启动请求。请查看诊断后重试。

# kind=button
launcher-engine-logs = 显示日志

launcher-engine-restart = 重新启动
launcher-attached-notice = 已连接到你从源码安装的版本
launcher-attached-help = 扫描由你从源码安装的服务运行。
    请在那里启动、停止和更新。
    退出此应用后，扫描仍会继续。
launcher-attached-stopped-title = 扫描已停止
launcher-attached-stopped-body = 你从源码安装的版本未运行。
    请在那里启动，扫描便会显示在这里。
launcher-host-starting = 正在启动扫描…
launcher-host-recovering = 正在重新启动扫描…
launcher-host-recovering-body = 扫描意外停止。
    将自动重试。
launcher-host-attention = 需要处理
launcher-host-attention-body = 扫描无法持续运行。
    请查看日志，然后尝试重新启动。
launcher-host-in-use-body = 另一个程序正打开着你的数据，因此扫描已停止。
    该程序停止后，扫描会自动恢复。
launcher-host-port-title = 端口 { $port } 正在使用中
launcher-host-port-body = 另一个程序正在使用该端口。该程序停止后，扫描就会开始。
launcher-host-port-holder-body = { $program } 正在使用该端口。{ $program } 停止后，扫描就会开始。
launcher-host-port-move-body = 另一个程序正在使用该端口。使用端口 { $free } 即可立即扫描，或等待该程序停止。
launcher-host-port-holder-move-body = { $program } 正在使用该端口。使用端口 { $free } 即可立即扫描，或等待 { $program } 停止。
launcher-port-use = 使用端口 { $port }
launcher-host-stopped = 扫描已停止
launcher-host-quit-note = 退出将停止扫描
launcher-host-stop-failed = 无法停止扫描。
    请重试。
launcher-move-body = 此副本无法在当前位置完成设置或更新。
    请将其拖入应用程序文件夹，然后从那里打开。
launcher-move-finder-help = 打开此副本和应用程序文件夹
launcher-elsewhere-title = 你的数据属于之前的设置
launcher-elsewhere-body = 之前在这台电脑上通过终端完成的设置，将你的数据保存在个人文件夹中。
    为了保护数据，此应用不会打开或更改它们。
launcher-elsewhere-keep = 继续使用之前的设置
launcher-elsewhere-keep-body = 请在终端中再次运行之前的设置，扫描便会显示在这里。
launcher-elsewhere-fresh = 使用此应用重新开始
launcher-elsewhere-fresh-body = 请将 .roleband 文件夹移到其他位置，然后重新打开此应用。
    不会删除任何内容。
launcher-elsewhere-finder-help = 打开存放数据库的文件夹
launcher-in-use-title = 另一个程序正在使用你的数据
launcher-in-use-body = 此应用之外的程序（例如在终端中运行的命令）正打开着你的数据。
    为了保护数据，此应用会等待该程序停止，然后自动启动。
launcher-in-use-restart = 重新启动这台电脑
launcher-in-use-restart-body = 重新启动会停止另一个程序，不会删除任何内容。
    然后重新打开此应用。
launcher-in-use-stop = 停止另一个程序
launcher-in-use-stop-body = 如果是你在终端中启动的，请在终端中停止它。
    之后此应用会自动启动。
launcher-update-stopped-title = 有一项更新未能完成
launcher-update-stopped-body = 你的数据和更新前做的备份都已保留。
    为了保护它们，在更新完成或撤销之前不会启动任何内容。
launcher-update-stopped-retry-body = 请重试以完成更新。如果再次中断，更新日志会说明原因。
launcher-update-stopped-unreadable-body = 这项更新是由此应用的另一个副本启动的，或者无法读取其进度，因此此副本无法完成它。更新日志说明了发生的情况。
launcher-update-stopped-finder-help = 在访达中显示更新日志
launcher-update-undo = 撤销更新
launcher-windows-update-undoing = 正在返回 { $version }
launcher-windows-update-undoing-body = 它将关闭并以 { $version } 重新打开，你的数据会回到更新前的状态。
launcher-windows-update-undo-failed = 无法返回 { $version }
launcher-windows-update-undo-failed-body = 你的数据没有变化。请重试；下面的详细信息说明了出错原因。
launcher-windows-update-undo-gone-body = { $version } 已无法下载，因此无法撤销此更新。你的数据没有变化；请检查是否有更新的版本。
launcher-windows-update-finishing = 正在完成到 { $version } 的更新
launcher-windows-update-unfinished = { $version } 未能完成
launcher-windows-update-unfinished-caption = 可以在上方撤销，或检查是否有更新的版本。
launcher-windows-update-installing = 正在安装 { $version }
launcher-windows-update-installing-body = Windows 完成后，它会以 { $version } 重新打开。
launcher-windows-update-install-failed = 无法安装 { $version }
# kind=heading
launcher-windows-setup-title = RoleBand 安装程序
# kind=heading
launcher-windows-setup-heading = 安装 RoleBand { $version }
# kind=sentence
launcher-windows-setup-body = 安装程序将下载 RoleBand 并将其安装到你的电脑上。需要管理员权限。
# kind=button
launcher-windows-setup-install = 安装
# kind=status
launcher-windows-setup-approving = 正在等待权限…
# kind=status
launcher-windows-setup-downloading = 正在下载 RoleBand…
# kind=status
launcher-windows-setup-installing = 正在安装 RoleBand…
# kind=heading
launcher-windows-setup-installed = RoleBand 已安装
# kind=sentence
launcher-windows-setup-installed-body = 此电脑上已安装版本 { $version }。
# kind=heading
launcher-windows-setup-not-approved = 安装已取消
# kind=sentence
launcher-windows-setup-not-approved-body = 安装 RoleBand 需要管理员权限。
# kind=heading
launcher-windows-setup-needs-windows-11 = 不支持此版本的 Windows
# kind=sentence
launcher-windows-setup-needs-windows-11-body = RoleBand 需要 Windows 11。
# kind=heading
launcher-windows-setup-store-only = 安装已被阻止
# kind=sentence
launcher-windows-setup-store-only-body = 此电脑只允许安装 Microsoft Store 中的应用。请联系你的管理员。
# kind=heading
launcher-windows-setup-other-account = 请从你自己的账户运行安装程序
# kind=sentence
launcher-windows-setup-other-account-body = 安装程序正以其他用户身份运行。请关闭它，然后不使用“以管理员身份运行”重新打开。
# kind=heading
launcher-windows-setup-download-failed = 下载失败
# kind=sentence
launcher-windows-setup-download-failed-body = 请检查网络连接，然后重试。
# kind=heading
launcher-windows-setup-failed = 安装失败
# kind=sentence
launcher-windows-setup-not-genuine-body = 无法验证下载的文件。未安装任何内容。
# kind=heading
launcher-windows-setup-no-release = 此安装程序副本无法安装 RoleBand
# kind=sentence
launcher-windows-setup-no-release-body = 它在构建时缺少版本信息。

# kind=button
launcher-notes-title = 新增功能
# kind=label
launcher-notes-installed = 已安装版本
# kind=button
launcher-notes-launcher-behind = 查看启动器更新
# kind=sentence
launcher-notes-rebuild = 从更新后的源代码文件夹重新构建启动器，或下载匹配的应用。
# kind=sentence
launcher-notes-empty = 此版本暂无发行说明。
# kind=status
launcher-notes-failed = 无法加载发行说明。请重试。
# kind=status
launcher-notes-loading = 正在加载发行说明…
# kind=button
launcher-notes-done = 完成

# kind=label
launcher-update-offered = 可用版本
# kind=status
launcher-update-checked = 版本检查已完成。
# kind=status
launcher-update-failed = 无法检查更新。请重试。
# kind=status
launcher-update-rate-limited = 请稍后重试。
# kind=button
launcher-update-how = 如何更新
# kind=button
launcher-update-later = 稍后
# kind=button
launcher-update-release-page = 查看版本
# kind=sentence
launcher-update-engine-instructions = 在你的源代码文件夹中运行 git pull，若有提示，再运行 ./setup.sh。
# kind=sentence
launcher-update-launcher-instructions = 退出启动器，然后在 Applications 中用匹配的下载替换它，或从更新后的源代码文件夹重新构建。

# kind=button
launcher-update-check-now = 立即检查
# kind=status
launcher-update-idle = 尚未检查


# kind=heading
launcher-guide-title = 安装应用
# kind=label
launcher-guide-copy = 复制
# kind=label
launcher-guide-open = 打开
# kind=label
launcher-guide-approve = 允许首次打开
# kind=label
launcher-guide-setup = 设置
# kind=sentence
launcher-guide-manual = 每一步由你确认。本指南无法检查你的电脑。
# kind=sentence
launcher-guide-requirements = 你需要一台搭载 Apple 芯片且运行 macOS 14 或更高版本的 Mac。此应用无法在搭载 Intel 处理器的 Mac 上打开。
# kind=sentence
launcher-guide-copy-body = 在安装窗口中，将应用拖到 Applications。等待复制完成。所需的一切都已包含在应用中。
# kind=button
launcher-guide-copied = 已复制
# kind=heading
launcher-guide-open-title = 打开已安装的应用
# kind=sentence
launcher-guide-open-body = 在 Finder 中打开 Applications，然后打开刚复制的应用。
# kind=sentence
launcher-guide-warning-body = 如果 Apple 提示无法验证此应用，请点按“完成”。下一步将说明如何允许首次打开。
# kind=button
launcher-guide-blocked = 看到此提示
# kind=button
launcher-guide-opened = 应用已打开
# kind=sentence
launcher-guide-example = 这是英文版 macOS 的示例。应用名称、语言和外观可能不同。
# kind=aria
launcher-guide-warning-alt = macOS 警告示例，完成按钮位于移到废纸篓下方
# kind=aria
launcher-guide-security-alt = 隐私与安全性页面的安全性部分中，应用对应的仍要打开按钮
# kind=sentence
launcher-guide-approve-body = 打开“隐私与安全性”，滚动到“安全性”。找到应用名称对应的条目。
# kind=sentence
launcher-guide-confirm = 如果你信任此次下载，请点按此应用对应的“仍要打开”，然后完成 macOS 的确认。
# kind=label
launcher-guide-missing = 没有仍要打开？
# kind=sentence
launcher-guide-missing-body = 再次尝试打开已安装的应用，点按“完成”关闭警告。返回“隐私与安全性”。可能需要重新打开此页面。
# kind=label
launcher-guide-different = 出现其他警告？
# kind=sentence
launcher-guide-different-body = 如果 macOS 提示应用已损坏或会损害你的 Mac，请停止操作并查看 Apple 指南。
# kind=sentence
launcher-guide-settings-fallback = 如果按钮未打开设置，请前往 系统设置 › 隐私与安全性 › 安全性。浏览器可能先询问是否打开设置。
# kind=button
launcher-guide-allowed = 已允许
# kind=heading
launcher-guide-setup-title = 在 RoleBand 中继续
# kind=sentence
launcher-guide-setup-body = 返回 Applications 并打开应用。出现欢迎页面后，在应用中继续设置。
# kind=button
launcher-guide-welcome = 看到欢迎页
# kind=sentence
launcher-guide-finished = 请在应用中继续。你可以关闭此指南。
# kind=sentence
launcher-guide-static = 由于 JavaScript 已关闭，下方显示所有步骤。
# kind=heading
launcher-guide-start = 从这里开始
# kind=sentence
launcher-guide-start-body = 打开应用之前，请先打开此指南。
# kind=sentence
launcher-guide-drag-caption = 然后将应用拖入 Applications。
# kind=label
launcher-guide-app = RoleBand
# kind=aria
launcher-guide-progress = 安装步骤

# kind=label
launcher-guide-settings-label = 设置未打开？

# kind=error
launcher-setup-browser-error = 无法打开浏览器。请重试。

# kind=status
launcher-setup-pending = 设置尚未完成
# kind=sentence
launcher-setup-pending-held = 继续设置后即开始扫描。
# kind=button
launcher-setup-finish = 完成设置

launcher-first-step-preparing = 准备

launcher-first-welcome-title = 开始使用你的雷达

launcher-first-welcome-body = 这台电脑负责扫描，你的雷达在浏览器中打开。
    设置只需一次，几分钟即可完成。

launcher-first-prepare = 准备这台电脑

launcher-first-prepare-caption = 本地数据库和排名模型。

launcher-first-login-choice = 选择是否在登录时打开

launcher-first-login-caption = 重新启动后仍可继续扫描。

launcher-first-open = 打开雷达

launcher-first-open-caption = 在浏览器中选择你要寻找的机会。

launcher-first-preparing-title = 正在准备

launcher-first-preparing-body = 只需准备一次，关闭此窗口后仍会继续。

launcher-first-failed-title = 设置已停止

launcher-first-database-failed = 无法创建数据库，因此其他准备工作尚未开始。

launcher-first-service-failed = 无法启动后台服务。
    请查看日志后重试。

launcher-first-offline-body = 模型正在等待连接。
    等待期间仍可打开雷达。

launcher-first-prepared-title = 这台电脑已准备就绪

launcher-first-prepared-body = 扫描所需的一切都已在这台电脑上就绪。

launcher-first-login-title = 重新启动后继续扫描

launcher-first-login-body = 登录时打开会在你登录后静默启动此应用。
    不会打开浏览器窗口。

launcher-first-login-toggle = 登录时打开

launcher-first-login-approval = macOS 需要你在登录项中批准。

launcher-first-updates-caption = 每天检查一次新版本。

launcher-first-notifications-caption = 新的首选和扫描问题。macOS 会请你允许。

launcher-first-settings-note = 你可以从菜单栏重新调整这些选项。

launcher-first-done-title = 你的雷达已准备就绪

launcher-first-done-body = 你的雷达在浏览器中打开，你可以在那里告诉它要找什么。

launcher-first-menu-hint = 菜单栏中的雷达会显示正在进行的每次扫描，并可随时打开雷达。

launcher-first-database = 数据库

launcher-first-database-creating = 正在创建数据库…

launcher-first-model = 排名模型

launcher-first-service = 后台服务

launcher-first-service-starting = 正在启动…

launcher-first-part-ready = 已就绪

launcher-first-part-failed = 未能完成

launcher-first-waiting = 等待中

launcher-first-model-ready = 已下载并验证

launcher-first-model-unused = 当前设置无需此模型

launcher-first-model-verifying = 正在验证下载内容…

launcher-first-model-downloading = 正在后台下载…

launcher-first-model-failed = 未能完成下载。
    将自动重试。

launcher-first-model-offline = 正在等待连接。
    连接恢复后会自动继续。


launcher-first-later-help = 准备工作会继续。
    你可以从菜单栏返回此处完成剩余设置。

launcher-first-busy = 正在准备…

launcher-windows-welcome-body = 此电脑负责扫描，你的雷达在浏览器中打开。
    首次设置只需几分钟。
launcher-windows-prepare = 准备此电脑
launcher-windows-prepared-title = 此电脑已准备就绪
launcher-windows-prepared-body = 扫描所需的内容已在此电脑上就绪。
launcher-windows-login-approval = 已在 Windows 设置的启动应用中关闭。
launcher-windows-login-managed = 此设置由你的组织管理。
launcher-windows-login-settings = 打开启动应用
launcher-windows-settings-note = 你可以随时在设置中更改这些选项。
launcher-windows-tray-hint = 通知区域中的雷达会显示正在进行的扫描，并可随时打开你的雷达。
launcher-windows-later-help = 准备工作会继续。
    你可以从通知区域返回此处完成剩余设置。
launcher-windows-on-pc = 此电脑
launcher-windows-port-caption = 雷达在端口 { $port } 打开。
launcher-windows-updates-unavailable = 此副本不会自动更新
launcher-windows-updates-store = Microsoft Store 会让此副本保持最新
launcher-windows-other-copy-github = 此电脑上还安装了来自 GitHub 的副本。每个副本各自保留历史记录，roleband 命令会使用最后打开的那个副本。
launcher-windows-other-copy-store = 此电脑上还安装了来自 Microsoft Store 的副本。每个副本各自保留历史记录，roleband 命令会使用最后打开的那个副本。
launcher-windows-roles-so-far = 目前已找到 { $count } 个职位
launcher-windows-reading = 正在读取 { $companies }
launcher-windows-and-more = { $names } 及另外 { $count } 家
launcher-windows-last-scan-today = 上次扫描：今天 { $time }
launcher-windows-last-scan-on = 上次扫描：{ $date } { $time }
launcher-windows-paused-body = 计划扫描会等待。仍可立即扫描。
launcher-windows-details = 详细信息
launcher-windows-restart-scanning = 重新开始扫描
launcher-windows-quit = 退出 RoleBand
launcher-windows-settings-title = RoleBand 设置
launcher-windows-open-logs = 打开日志
launcher-windows-last-lines = 引擎最后的输出
launcher-windows-check-updates = 检查更新
launcher-windows-update-to = 更新到版本 { $version }
launcher-windows-login-toggle = 随 Windows 启动
launcher-windows-history = 你的扫描记录
launcher-windows-history-kept = { $path } · 卸载后仍会保留
launcher-windows-history-deleted = { $path } · 卸载后会被删除
launcher-windows-open-folder = 打开文件夹
launcher-windows-step = 第 { $step } 步，共 { $total } 步
launcher-windows-login-choice = 选择是否随 Windows 启动
launcher-windows-login-body = 登录 Windows 时，扫描可在后台开始。
    不会打开浏览器窗口。
launcher-windows-tray-title = 让雷达留在时钟旁
launcher-windows-tray-body = Windows 会把新图标隐藏在 ^ 后面。在“其他系统托盘图标”中打开雷达，即可看到每次扫描的进度。
launcher-windows-taskbar-settings = 任务栏设置

# kind=label
launcher-panel-scan = 扫描
# kind=label
launcher-panel-settings = 设置
# kind=label
launcher-panel-about = 关于
# kind=tooltip
launcher-panel-open-radar-help = 在浏览器中打开你的职位
# kind=tooltip
launcher-panel-open-radar-waiting = 后台服务响应后可用
# kind=aria
launcher-panel-about-offer = 关于，有可用更新
# kind=heading
launcher-panel-on-mac = 在这台电脑上
# kind=heading
launcher-panel-in-browser = 在浏览器中
# kind=label
launcher-panel-scan-times = 扫描时间
# kind=label
launcher-panel-all-settings = 全部设置
# kind=tooltip
launcher-panel-opens-browser = 在浏览器中打开
# kind=sentence
launcher-panel-login-approval = 正在等待你在系统设置中批准。

launcher-notifications = 通知

launcher-notifications-caption = 新的首选和扫描问题。

launcher-notifications-refused = 此应用的通知已在系统设置中关闭。

launcher-notifications-waiting = macOS 正在等你回答。请看屏幕右上角，或点按时钟。

launcher-notifications-settings = 打开通知设置
launcher-panel-port = 端口
launcher-panel-port-caption = 雷达在 127.0.0.1:{ $port } 打开。
launcher-panel-port-change = 更改
launcher-panel-port-field = 端口号
launcher-panel-port-save = 使用此端口
launcher-panel-port-cancel = 取消
launcher-panel-port-note = 你的数据会随之迁移。主题、语言和已保存的筛选条件将重新开始。
launcher-panel-port-invalid = 请选择 1024 到 65535 之间的数字。
launcher-panel-port-busy = 端口 { $port } 正在使用中，请选择其他端口。
launcher-panel-port-blocked = 浏览器无法打开端口 { $port }，请选择其他端口。
launcher-panel-port-failed = 无法切换到端口 { $port }，请重试。
launcher-panel-port-default = 返回端口 { $port }
# kind=status
launcher-panel-version = 版本 { $version }
# kind=heading
launcher-panel-updates = 更新
# kind=label
launcher-panel-check-automatically = 自动检查
# kind=sentence
launcher-panel-check-automatically-caption = 每天检查一次新版本。
# kind=label
launcher-panel-update-window = 更新窗口
# kind=sentence
launcher-panel-update-window-caption = 新版本就绪时打开。
# kind=heading
launcher-panel-open-source = 开源
# kind=label
launcher-panel-star = 在 GitHub 上加星标
# kind=sentence
launcher-panel-star-caption = 最简单的致谢方式。
# kind=label
launcher-panel-feedback = 反馈意见
# kind=sentence
launcher-panel-feedback-caption = 报告问题或提出建议。
# kind=status
launcher-panel-checked = 检查于 { $time }
# kind=status
launcher-panel-status-up-to-date = 已是最新
# kind=status
launcher-panel-status-checking = 正在检查更新
# kind=status
launcher-panel-status-failed = 无法检查
# kind=status
launcher-update-ready = 版本 { $version } 已就绪
launcher-update-window-body = 此更新包括改进和错误修复。
launcher-update-window-body-important = 此更新包括重要的改进和修复，建议所有用户安装。
# kind=button
launcher-update-install = 更新
launcher-update-read-first = 先阅读
launcher-update-released = 发布于 { $date }
launcher-update-before-you-update = 更新前须知
# kind=status
launcher-update-downloading = 正在下载 { $version }
# kind=status
launcher-update-verifying = 正在检查 { $version }
# kind=status
launcher-update-restarting = 正在重启以完成更新
# kind=status
launcher-update-progress = { $received } / { $total }
# kind=button
launcher-update-cancel = 取消
# kind=status
launcher-update-paused = 下载已暂停
# kind=sentence
launcher-update-paused-caption = 联网后继续。
# kind=status
launcher-update-download-failed = 无法下载 { $version }
# kind=sentence
launcher-update-download-failed-caption = 服务器没有响应。
# kind=status
launcher-update-check-failed = { $version } 未通过校验
# kind=sentence
launcher-update-nothing-installed = 未安装任何内容。
# kind=tooltip
launcher-update-check-failed-help = 下载的不是已签名的版本，已将其删除。
launcher-update-signer-changed = { $version } 的签名不同
launcher-update-signer-changed-caption = 请从它的版本页面下载并安装。
launcher-update-signer-changed-help = 此版本使用新证书签名，因此无法自行替换你的副本。你的雷达保持不变。
# kind=status
launcher-update-no-space = 空间不足
# kind=sentence
launcher-update-no-space-caption = 需要 { $size } 可用空间。
# kind=tooltip
launcher-update-no-space-help = 用于下载以及更新前为你的雷达创建的备份。
# kind=status
launcher-update-restart-failed = 无法重启
# kind=status
launcher-update-updated = 已更新到 { $version }
# kind=status
launcher-update-rolled-back = 已回到 { $version }
# kind=sentence
launcher-update-rolled-back-caption = { $version } 未能启动。没有丢失任何内容。
# kind=aria
launcher-update-dismiss = 关闭
# kind=link
launcher-panel-licences = 许可
# kind=heading
launcher-scan-title-scanning = 正在扫描公司
# kind=heading
launcher-scan-title-stopping = 正在停止扫描
# kind=heading
launcher-scan-title-requesting = 正在开始扫描
# kind=heading
launcher-scan-title-idle = 扫描完成
# kind=heading
launcher-scan-title-stopped = 扫描已停止
launcher-scan-title-adding = 正在添加最后的职位
launcher-scan-title-finishing = 正在收尾
# kind=status
launcher-scan-today-at = 今天 { $time }
# kind=aria
launcher-scan-progress = 扫描已完成 { $percent }%
# kind=label
launcher-scan-roles-found = 已找到职位
# kind=label
launcher-scan-postings = 职位发布
# kind=label
launcher-scan-still-scanning = 仍在扫描
# kind=label
launcher-scan-recorded = 已记录
# kind=label
launcher-scan-finished = 已完成
launcher-scan-to-add = 待添加
# kind=label
launcher-scan-companies-read = 家公司
# kind=label
launcher-scan-new-roles = 新职位
# kind=tooltip
launcher-scan-new-roles-open = 在浏览器中打开这些新职位
# kind=sentence
launcher-scan-kept = 目前找到的职位会保留在你的雷达上。
# kind=status
launcher-scan-next = 下次扫描：{ $time }
# kind=status
launcher-scan-next-soon = 即将进行下次扫描
# kind=status
launcher-scan-paused-until = 暂停至 { $time }
# kind=status
launcher-scan-schedule-off = 计划扫描已关闭
# kind=tooltip
launcher-scan-schedule-off-help = 已被引擎设置 { $setting } 关闭。你仍可以立即扫描。
# kind=link
launcher-scan-edit-schedule = 编辑计划
# kind=button
launcher-scan-resume = 恢复
# kind=tooltip
launcher-scan-resume-help = 计划扫描将重新开始
# kind=tooltip
launcher-scan-opens-schedule = 在浏览器中打开计划
# kind=button
launcher-scan-pause = 暂停
# kind=button
launcher-scan-paused = 已暂停
# kind=tooltip
launcher-pause-help = 暂停只影响计划扫描。正在进行的扫描会继续。
# kind=sentence
launcher-scan-summary-live = 正在扫描：{ $companies }。目前找到的职位：{ $pending }。已完成公司的职位：{ $recorded }。
# kind=sentence
launcher-scan-summary-last = 上次扫描：已扫描 { $companies } 家公司，发现 { $roles } 个新职位，记录 { $postings } 条招聘信息。
# kind=sentence
launcher-scan-summary-stopped = 扫描已停止：已扫描 { $companies } 家公司，发现 { $roles } 个新职位，记录 { $postings } 条招聘信息。
launcher-scan-summary-read = 已扫描 { $companies } 家公司。已记录 { $recorded } 个职位，还有 { $pending } 个待添加。
