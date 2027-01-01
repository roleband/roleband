## ai：en/ai.ftl 的简体中文翻译

## features/intelligence/AimLine.tsx
ai-aim-line-your-aim-in-one-sentence = 你的目标（一句话）
ai-aim-line-roles-closest-to-it-come = 在“最佳匹配”中，最接近目标的{ -role(num: "other") }排在前面。它不会隐藏任何{ -role(num: "one") }。
ai-aim-line-couldn-t-save-your-aim = 无法保存你的目标。请重试。
ai-aim-line-cancel = 取消
ai-aim-line-save = 保存
ai-aim-line-open-roles-ranked-by-how = { $total } 个在招{ -role(num: "other") }，按契合程度排序
ai-aim-line-open-roles-ranked-by-what = { $total } 个在招{ -role(num: "other") }，按你保存和隐藏的内容排序
ai-aim-line-open-roles-sorted-by-date = { $total } 个在招{ -role(num: "other") }，按日期排序。排序准备好后，你的目标 { $q } 会为它们排序。
ai-aim-line-open-roles-sorted-by-date-2 = { $total } 个在招{ -role(num: "other") }，按日期排序
ai-aim-line-your-aim = 你的目标
ai-aim-line-example = 气候科技公司的产品设计岗位，欧洲远程
ai-aim-line-add-your-aim = { $choice ->
    [yes] 编辑你的目标
   *[no] 添加你的目标
}

## features/intelligence/AssistantsCard.tsx
ai-assistants-card-assistant-apps = 助手应用
ai-assistants-card-allow-assistant-apps-to-connect = 允许助手应用连接
ai-assistants-card-run-this-once-in-a = 在终端中运行一次，然后重启应用。
ai-assistants-card-let-the-app-run-commands = 允许该应用运行命令，然后让它运行这条命令。
ai-assistants-card-command-guide = 如何使用该命令
ai-assistants-card-done = 完成
ai-assistants-card-anthropic = Anthropic
ai-assistants-card-openai = OpenAI
ai-assistants-card-any-app-that-can-run-commands = 任何能运行命令的应用
ai-assistants-card-assistant-apps-2 = 助手应用
ai-assistants-card-allow-assistant-apps-to-connect-2 = 先允许助手应用连接
ai-assistants-card-off-nothing-leaves-this-computer = { $choice ->
    [yes] 仅与你连接的应用共享
   *[no] 不会有任何内容离开这台电脑
}
ai-assistants-card-clipboard-access-was-blocked-select = 无法复制。请选中文本后自行复制。
ai-assistants-card-copy = { $choice ->
    [yes] 已复制
   *[no] 复制
}

## features/intelligence/CapabilitiesCard.tsx
ai-capabilities-card-extended-capabilities = 扩展功能
ai-capabilities-card-your-own-model = 你自己的模型
ai-capabilities-card-finds-duplicate-job-posts-only = { $value } · 查找重复的{ -posting(num: "other") }，仅在你要求时运行
ai-capabilities-card-apple-intelligence = Apple Intelligence
ai-capabilities-card-experimental-we-are-still-testing = { $value } · 实验性
ai-capabilities-card-ready = 就绪
ai-capabilities-card-online-model-services = AI 提供商
ai-capabilities-card-none-connected = 未添加 ·
ai-capabilities-card-add = 添加
ai-capabilities-card-send-postings-to-online-services = 允许使用 AI 提供商
ai-capabilities-card-the-example-says = 示例为
ai-capabilities-card-it-found = 它找到
ai-capabilities-card-found-pay = { $band } · { $basis ->
    [base] 基本工资
    [total] 总薪酬
   *[unclear] 未注明是基本工资还是总薪酬
} · { $period ->
    [year] 每年
    [month] 每月
    [hour] 每小时
   *[unclear] 未注明周期
}
ai-capabilities-card-quote-from-the-posting = { -posting(num: "one") }原文引用
ai-capabilities-card-reason = 原因
ai-capabilities-card-no-connection-saved = 未保存连接
ai-capabilities-card-running-model-not-loaded = 运行中，模型未加载
ai-capabilities-card-not-installed = 未安装
ai-capabilities-card-server-stopped = 服务器已停止
ai-capabilities-card-extended-capabilities-2 = 扩展功能
ai-capabilities-card-use-your-own-model = 使用你自己的模型
ai-capabilities-card-save-a-connection-first-then = { $choice ->
    [yes] 启动本地 AI 服务器
   *[no] 请先保存一个连接
}
ai-capabilities-card-start = { $choice ->
    [v1] 处理中…
    [v2] 停止
   *[v3] 启动
}
ai-capabilities-card-configure-your-own-model = 配置你自己的模型
ai-capabilities-card-enable-apple-intelligence = 开启 Apple Intelligence
ai-capabilities-card-test-apple-intelligence = 测试 Apple Intelligence
ai-capabilities-card-turn-apple-intelligence-on-to = 开启 Apple Intelligence 后即可测试
ai-capabilities-card-test = { $choice ->
    [yes] 测试中…
   *[no] 测试
}
ai-capabilities-card-nothing-is-sent = { $choice ->
    [yes] 添加提供商后允许发送
   *[no] 不会有任何内容离开这台电脑
}
ai-capabilities-card-off-nothing-is-sent = { $choice ->
    [yes] 开启 · 只使用你开启的提供商
   *[no] 关闭 · 不会有任何内容离开这台电脑
}
ai-capabilities-card-no-pay-range-found = { $choice ->
    [v1] 测试失败
    [v2] 回答与{ -posting(num: "one") }不符
    [v3] 运行正常
    [v4] 找到了公布的薪酬区间
   *[v5] 未找到公布的薪酬区间
}
ai-capabilities-card-on-device = 在这台电脑上
ai-capabilities-card-allow-sending-postings-to-online = { $choice ->
    [yes] 开启 { $name } 后即可使用
   *[no] 请先允许使用 AI 提供商
}
ai-capabilities-card-blocked-online-services-are-switched = { $choice ->
    [v1] 已允许
    [v2] 关闭
   *[v3] 已阻止 · AI 提供商已关闭
}
ai-capabilities-card-connection-ready-ms = 连接就绪 · { $latency_ms } ms
ai-capabilities-card-use = 使用 { $name }
ai-capabilities-card-no-key = { $choice ->
    [yes] 密钥已保存
   *[no] 无密钥
}
ai-capabilities-card-test-2 = 测试 { $name }
ai-capabilities-card-configure = 配置 { $name }

## features/intelligence/CloudDialog.tsx
ai-cloud-dialog-a-direct-api-connection-billed = 使用你自己的 API 密钥，与任何 ChatGPT 或 Claude 订阅分开计费。
ai-cloud-dialog-name = 名称
ai-cloud-dialog-provider = 提供商
ai-cloud-dialog-server-address-https = 服务器地址（HTTPS）
ai-cloud-dialog-model-id = 模型 ID
ai-cloud-dialog-api-key = API 密钥
ai-cloud-dialog-enable-this-connection = 开启此提供商
ai-cloud-dialog-could-not-save = 无法保存
ai-cloud-dialog-could-not-delete = 无法删除
ai-cloud-dialog-add-an-online-model-service = { $choice ->
    [yes] 配置 { $name }
   *[no] 添加 AI 提供商
}
ai-cloud-dialog-openai-api = OpenAI API
ai-cloud-dialog-anthropic-api = Anthropic API
ai-cloud-dialog-other-openai-compatible = 其他兼容 OpenAI 的服务
ai-cloud-dialog-required-to-test = { $choice ->
    [yes] 留空则保留已保存的密钥
   *[no] 测试时必填
}
ai-cloud-dialog-delete = { $choice ->
    [yes] 确认删除 { $name }
   *[no] 删除
}
ai-cloud-dialog-delete-2 = { $choice ->
    [yes] 确认删除
   *[no] 删除
}
ai-cloud-dialog-save = { $choice ->
    [yes] 保存中…
   *[no] 保存
}

## features/intelligence/FitField.tsx
ai-fit-field-fit-of-open-roles-rising = { $total } 个在招{ -role(num: "other") }的匹配度，从弱到强；{ $join }。选择一个等级即可预览其中的{ -role(num: "other") }。
ai-fit-field-roles = { $label }：{ $count } 个{ -role(num: "other") }

## features/intelligence/IntelligenceSection.tsx
ai-intelligence-section-preparing-matching-mb = 正在准备排序
ai-intelligence-section-new-roles-added-today = 今日新增 { $n } 个{ -role(num: "other") }
ai-intelligence-section-no-new-roles-today = 今日没有新{ -role(num: "other") }
ai-intelligence-section-fit-ranking = 匹配度排名
ai-intelligence-section-preview = 预览
ai-intelligence-section-the-strongest-of-roles = { $label } 中最强的 · { $n } 个{ -role(num: "other") }
ai-intelligence-section-your-best-matches = 最契合你的职位
ai-intelligence-section-loading = 加载中…
ai-intelligence-section-nothing-lands-in-right-now = 目前 { $value } 中没有{ -role(num: "other") }
ai-intelligence-section-more = 还有 { $max } 个 ·
ai-intelligence-section-open-the-board = 打开雷达
ai-intelligence-section-intelligence = AI
ai-intelligence-section-fit-ranking-2 = 匹配度排名
ai-intelligence-section-all-are-at-right-now = （目前这 { $length } 个都在 { $top }）
ai-intelligence-section-this-band = 这个等级

## features/intelligence/LocalModelDialog.tsx
ai-local-model-dialog-your-own-model = 你自己的模型
ai-local-model-dialog-a-model-server-you-run = 仅用于比较两条{ -posting(num: "other") }。不会有任何内容离开这台电脑。
ai-local-model-dialog-server-type = 服务器类型
ai-local-model-dialog-server-address = 服务器地址
ai-local-model-dialog-generation-and-reasoning-parameters = 模型设置
ai-local-model-dialog-max-tokens = 最大 token 数
ai-local-model-dialog-temperature = 温度
ai-local-model-dialog-top-p = Top p
ai-local-model-dialog-timeout-s = 超时（秒）
ai-local-model-dialog-thinking-budget = 思考预算
ai-local-model-dialog-enable-model-thinking = 先思考再回答
ai-local-model-dialog-ms = { $wall_time_ms } ms
ai-local-model-dialog-could-not-switch-connection = 无法切换连接
ai-local-model-dialog-could-not-reach-the-model = 无法连接本地 AI 服务器
ai-local-model-dialog-configure-your-own-model = 配置你自己的模型
ai-local-model-dialog-saved-connections = 已保存的连接
ai-local-model-dialog-omlx-managed = oMLX，在这里启动
ai-local-model-dialog-optional = { $choice ->
    [yes] 留空则保留已保存的密钥
   *[no] 可选
}
ai-local-model-dialog-connection-incomplete = { $choice ->
    [yes] 连接成功
   *[no] 连接未完成
}
ai-local-model-dialog-test-connection = { $choice ->
    [yes] 测试中…
   *[no] 测试连接
}

## features/intelligence/MatchingModel.tsx
ai-matching-model-local-ai-model = 排序模型
ai-matching-model-downloading-of-mb = · 正在下载，{ $round }/{ $round2 } MB
ai-matching-model-switching-to-the = 正在切换到{ $nAME_LOWER }
ai-matching-model-of-roles-updated = 已更新 { $done }/{ $total } 个{ -role(num: "other") }
ai-matching-model-not-downloaded = · 未下载
ai-matching-model-the-could-not-be-downloaded = 无法下载{ $value }。
ai-matching-model-could-not-be-downloaded = 无法下载排序模型。
ai-matching-model-check-your-internet-connection-and = 请检查网络连接后重试。
ai-matching-model-use-the = 使用{ $nAME_LOWER }
ai-matching-model-current = · 当前
ai-matching-model-choose-automatically = 自动选择
ai-matching-model-switch-to-the = 切换到{ $nAME_LOWER }
ai-matching-model-the-switch-to-the-is = 切换到{ $nAME_LOWER }已暂停。
ai-matching-model-the-rest-finishes-tonight-on = 剩余部分会在今晚自动完成。
ai-matching-model-finish-now = { $choice ->
    [yes] 立即完成（{ $estimate }）
   *[no] 立即完成
}
ai-matching-model-go-back-to-the = 返回{ $nAME_LOWER }
ai-matching-model-the-small-model-is-built = 小模型适用于 { $b } 内存。这台电脑的内存大小未知，因此两个模型都可以使用。
ai-matching-model-gb = { $ramThresholdGb } GB
ai-matching-model-it-is-the-right-fit = 它适用于这台电脑的 { $b } 内存。
ai-matching-model-gb-2 = { $ramGb } GB
ai-matching-model-roles-re-ranked = 已重新排序 { $corpusTotal } 个{ -role(num: "other") }
ai-matching-model-roles = { $corpusTotal } 个{ -role(num: "other") }
ai-matching-model-re-ranked = 已重新排序
ai-matching-model-keep-working-while-it-runs = 运行时可继续工作
ai-matching-model-stop-anytime-restart-anytime-nothing = 随时停止、随时重启，不会丢失任何进度。
ai-matching-model-keep-the-computer-awake-until = 完成前保持电脑唤醒
ai-matching-model-start-the-switch = 开始切换
ai-matching-model-big-model = 大模型
ai-matching-model-small-model = 小模型
ai-matching-model-big-model-2 = 大模型
ai-matching-model-small-model-2 = 小模型
ai-matching-model-under-a-minute = 不到一分钟
ai-matching-model-about-min = 约 { $minutes } 分钟
ai-matching-model-about-hr = 约 { $round } 小时
ai-matching-model-matching-model = 排序模型
ai-matching-model-download-progress = 下载进度
ai-matching-model-stop-and-go-back-to = { $choice ->
    [yes] 正在停止…
   *[no] 停止并返回{ $nAME_LOWER }
}
ai-matching-model-switching-progress = 切换进度
ai-matching-model-text = { $choice ->
    [yes] { " " }· 剩余 { $left }
   *[no] { "" }
}
ai-matching-model-stop-and-go-back-to-2 = { $choice ->
    [yes] 正在停止…
   *[no] 停止并返回{ $value }
}
ai-matching-model-other-model = 另一个模型
ai-matching-model-roles-ranked = { $choice ->
    [yes] 已更新 { $value }/{ $corpus_total } 个{ -role(num: "other") }
   *[no] 已排序 { $corpus_embedded } 个{ -role(num: "other") }
}
ai-matching-model-the-big-model-produces-better = 大模型的效果更好。
ai-matching-model-switch-only-if-you-want = 只有在需要释放内存时才切换。
ai-matching-model-small-model-is-built-for = 小模型适用于
ai-matching-model-your-computer-has = 这台电脑的内存为
ai-matching-model-local-ai-model-switch = 排序模型切换

## features/intelligence/OriginBadge.tsx
ai-origin-badge-cloud-connected = { $choice ->
    [yes] 在这台电脑上
   *[no] 会离开这台电脑
}

## features/intelligence/AssistantsCard.tsx（手工添加）
ai-assistants-card-app-claude-code = Claude Code
ai-assistants-card-app-codex-app = Codex 应用
ai-assistants-card-app-other-app = 其他应用
ai-assistants-card-what-apps-do = 它们会读取并更新你的求职进展。
ai-assistants-card-up-to-the-app = 它们读取的内容会发送给各应用使用的 AI 模型。
ai-assistants-card-not-shared = 不共享：{ $list }。
ai-assistants-card-local-only = 仅限本地 AI：{ $list }。
ai-assistants-card-changes-off = 已关闭的更改：{ $list }。
ai-assistants-card-read-only = 只读。
ai-assistants-card-all-apps = 所有应用
ai-assistants-card-activity = 活动记录
ai-assistants-card-connect = 连接
ai-assistants-card-update = 更新
ai-assistants-card-connect-claude-code = 连接 Claude Code
ai-assistants-card-connect-the-codex-app = 连接 Codex 应用
ai-assistants-card-connect-another-app = 连接其他应用
ai-assistants-card-app-state = { $state ->
    [connected] { $service } · 已连接
    [used] { $service } · { $age }使用过
    [outdated] { $service } · 有可用更新
    [rule-missing] { $service } · 每条命令前都会询问
    [read-only] { $service } · 被只读模式阻止
   *[none] { $service }
}
ai-assistants-card-other-used = { $age }使用过
ai-assistants-card-credential-state = { $state ->
    [pending] { $service } · 等待你允许
   *[revoked] { $service } · 访问已撤销
}
ai-assistants-card-allow = 允许
ai-assistants-card-connected = 已连接
ai-assistants-card-reconnect = 再次运行命令即可重新连接
ai-access-dialog-title = 所有应用可获取的内容
ai-access-dialog-all-apps-note = 适用于所有应用。可在各应用的卡片上单独调整。
ai-access-dialog-app-title = { $app } 可获取的内容
ai-access-dialog-app-data = 可读取的数据
ai-access-dialog-app-changes = 可做的更改
ai-access-dialog-shared = 共享
ai-access-dialog-held-for-all = 已对所有应用保留。
ai-access-dialog-locked-cell = { $row }：已对所有应用保留
ai-access-dialog-match-all-apps = 与所有应用一致
ai-access-dialog-revoke = 撤销访问
ai-access-dialog-revoke-note = 该应用会立即停止工作。要再次使用，请重新连接，并在它的卡片上允许它。
ai-access-dialog-data = 应用读取的数据
ai-access-dialog-changes = 应用可做的更改
ai-access-dialog-any-model = 任何 AI 模型
ai-access-dialog-local-only = 仅限本地 AI
ai-access-dialog-local-only-tip = 仅由在这台电脑上运行的 AI 读取。助手应用不会获得它。
ai-access-dialog-not-shared = 不共享
ai-access-dialog-on = 开启
ai-access-dialog-off = 关闭
ai-access-dialog-postings = 招聘信息
ai-access-dialog-market-statistics = 市场统计
ai-access-dialog-progress-and-notes = 进度和备注
ai-access-dialog-progress-and-notes-note = 包括你的评论、面试备注，以及你告诉助手的内容（需同时共享个人资料）。
ai-access-dialog-offer = 录用条件
ai-access-dialog-profile = 个人资料
ai-access-dialog-profile-note = 包括你的背景，以及你告诉助手的内容（需同时共享进度和备注）。
ai-access-dialog-tracking-progress = 跟踪进度
ai-access-dialog-keeping-findings = 保存发现
ai-access-dialog-keeping-findings-note = 包括保留你告诉助手的内容，以及在你要求时忘记它。
ai-access-dialog-tuning-the-radar = 调整雷达
ai-access-dialog-controlling-collection = 控制收集
ai-access-dialog-cell = { $row }：{ $column }
ai-access-dialog-share-everything = 重新共享全部

## 默认连接名称（手工添加）
ai-local-model-dialog-default-name = 你自己的模型

## features/intelligence/CapabilitiesCard.tsx
ai-capabilities-card-ms = { $latency_ms } ms

## AI 页面的服务器文本
ai-availability-available = 已就绪。
ai-availability-disabled-by-flag = 已关闭。
ai-availability-sdk-absent = Apple Intelligence 需要 Apple 芯片上的 macOS 26 或更高版本。
ai-availability-apple-intelligence-disabled = Apple Intelligence 已关闭。请在系统设置中开启。
ai-availability-device-ineligible = 这台电脑不支持 Apple Intelligence。
ai-availability-model-not-ready = 尚未就绪，可能仍在下载。
ai-availability-not-configured = 尚未配置任何模型。请在 设置 › AI 中添加一个。
ai-availability-server-unreachable = 本地 AI 服务器没有响应。请启动它，然后再次测试。
ai-availability-egress-not-permitted = AI 提供商已关闭。请在 设置 › AI 中开启。
ai-origin-none = 未运行任何模型
ai-origin-on-device = 在这台电脑上：Apple Intelligence
ai-origin-this-mac = 在这台电脑上：你自己的模型
ai-origin-cloud = 已发送到 AI 提供商
ai-self-test-prefiltered = 文本中没有发现薪酬信息，因此没有调用模型。这对大多数{ -posting(num: "other") }来说很正常。
ai-self-test-model-failed = 模型没有给出可用的回答（{ $failure }）。
ai-local-test-max-tokens = 回答在达到“最大 token 数”时被截断。请调高后再测试。
ai-local-test-succeeded = 已连接，模型已回答。
ai-local-server-action-failed = { $action ->
    [start] 无法启动本地 AI 服务器。请自行启动，然后测试连接。
   *[stop] 无法停止本地 AI 服务器。请自行停止。
}

## 本地服务器响应时的状态
ai-capabilities-card-running = 运行中

## 读取失败时的说明。
ai-intelligence-section-matches-load-failed = 无法加载最契合你的职位
ai-intelligence-section-band-load-failed = 无法加载此等级的职位
ai-egress-title = 允许使用 AI 提供商？
ai-egress-destinations = 已保存的提供商
ai-egress-empty = 尚未添加 AI 提供商。
ai-egress-allow = 允许

ai-capabilities-card-apple-experimental = 实验性

ai-capabilities-card-apple-off-in-system-settings = 已在系统设置中关闭

ai-capabilities-card-apple-downloading = 正在下载

ai-capabilities-card-apple-needs-macos = 需要 Apple 芯片上的 macOS 26 或更高版本

ai-capabilities-card-apple-not-supported = 这台电脑不支持

ai-local-server-start-pending = 本地 AI 服务器仍在启动。请一分钟后再查看。

## features/intelligence/TopPicksCard.tsx
ai-top-picks-card-load-failed = 无法加载首选设置
ai-top-picks-card-status = { $state ->
    [checked] 开启 · { $host } { $when }检查过
    [first] 开启 · { $host } 还没有检查过
    [late] 开启 · { $host } 上次检查是{ $when }
    [stopped] 开启 · { $host } { $when }提前停止了检查
    [disconnected] 开启 · { $host } 已不再连接
    [asks] 开启 · { $host } 每条命令前都会询问
    [read-only] 开启 · { $host } 被只读模式阻止
    [paused-checked] 关闭 · { $host } 上次检查是{ $when }
   *[paused] 关闭 · 检查已暂停
}
ai-top-picks-card-check = 在每次扫描中检查首选
ai-top-picks-card-check-note = 关闭后会停止检查和提醒，并保留你要找的内容。
ai-top-picks-card-pause-failed = 无法暂停检查。请重试。
ai-top-picks-card-brief = 你要找的
ai-top-picks-card-brief-none = 你的助手还没有写下来。
ai-top-picks-card-sentence = 在 RoleBand 中更新我的首选
ai-top-picks-card-limit = 每天最多读取的{ -role }数
ai-top-picks-card-limit-note = 限制一天的阅读最多能用掉你多少套餐额度。你的助手也可以更改它。
ai-top-picks-card-limit-range = 请输入 1 到 { $max } 之间的整数。
ai-top-picks-card-limit-failed = 无法保存每日上限。请重试。
ai-top-picks-card-remove-title = 删除你的简历和偏好
ai-top-picks-card-remove-note = 删除简历、从中读取的内容、你要找的内容，以及以往首选的理由。你保存的{ -role }仍然保留。
ai-top-picks-card-remove = 删除
ai-top-picks-card-remove-confirm-title = 删除你的简历和偏好？
ai-top-picks-card-remove-confirm = 此操作无法撤销。备份中可能仍有副本。检查会停止，直到你重新设置首选。
ai-top-picks-card-remove-failed = 无法删除。请重试。
ai-top-picks-card-removed = 你的简历和偏好已删除。
ai-top-picks-card-remove-told = 同时删除你告诉助手的内容
ai-top-picks-card-removed-told = 你的简历、偏好和你告诉助手的内容已删除。

ai-told-card-title = 你告诉助手的内容
ai-told-card-intro = 为每个{ -role(num: "one") }保留，这样助手不会重复问你。在你共享进度和备注以及个人资料期间，助手会读取这些内容，并从你置顶的开始。
ai-told-card-load-failed = 无法加载你告诉助手的内容
ai-told-card-or-earlier = { $date }或更早
ai-told-card-by = { $by ->
    [person] 由你填写
    [claude-code] 由 Claude Code 保留
    [codex] 由 Codex 保留
   *[other] 由助手保留
}
ai-told-card-role = 谈到 { $company } 的 { $title } 时提及
ai-told-card-pinned = 已置顶
ai-told-card-forgotten = 已忘记：没有助手能看到它。
ai-told-card-restore = 恢复
ai-told-card-pin = 置顶
ai-told-card-unpin = 取消置顶
ai-told-card-correct = 更正
ai-told-card-delete = 删除
ai-told-card-earlier = { $count } 个更早的说法
ai-told-card-show-all = 查看全部 { $count } 条
ai-told-card-show-fewer = 收起
ai-told-card-field = 用你自己的话
ai-told-card-too-long = 请不要超过 { $max } 个字符。
ai-told-card-save-failed = 无法保存。请重试。
ai-told-card-delete-title = 删除这条内容？
ai-told-card-delete-note = { $earlier ->
    [yes] 此操作无法撤销，更早的说法也会一并删除。此前创建的备份中可能仍保留它们。
   *[no] 此操作无法撤销。此前创建的备份中可能仍保留它。
}
ai-told-card-delete-all = 全部删除
ai-told-card-delete-all-title = 删除你告诉助手的所有内容？
ai-told-card-delete-all-note = 此操作无法撤销，助手会再次问你。此前创建的备份中可能仍保留这些内容。
ai-told-card-delete-failed = 无法删除。请重试。
ai-told-card-deleted = 你告诉助手的内容已删除。
