applications-board-load-failed = 无法加载求职进展

applications-board-scroll-back = 显示前面的列

applications-board-scroll-on = 显示后面的列

applications-column-decided = 已决定

applications-column-closed = 未通过或已关闭

applications-column-count-of = { $count }/{ $total }

applications-no-matches = 没有符合这些筛选条件的内容。

applications-empty = 求职进展中暂无内容

applications-empty-hint = 在你的雷达上保存一个{ -role(num: "one") }，即可将它添加到这里。

applications-empty-radar = 打开雷达

applications-column-menu = { $column }列选项

applications-column-hide = 隐藏此列

applications-column-hide-last = 看板上始终保留一列

applications-search-label = 按公司或职位名称搜索求职进展

applications-search-placeholder = 搜索公司或职位名称…

applications-filter-highlight-instead = 改为高亮

applications-filter-reset = 全部重置

applications-filter-remove = 移除筛选条件：{ $filter }

applications-filter-menu = 筛选求职进展

applications-filter-quick = 快速筛选

applications-quick-overdue = 已逾期

applications-quick-due-week = 7 天内到期

applications-quick-needs-next = 待定下一步

applications-quick-quiet = 久无回音

applications-quick-stalled = 停滞

applications-quick-high-priority = 高优先级

applications-filter-while = 筛选时

applications-mode-only = 仅显示匹配项

applications-mode-only-hint = 不匹配的项不再显示。

applications-mode-highlight = 高亮匹配项

applications-mode-highlight-hint = 全部保留，不匹配的项变淡。

applications-columns = 列

applications-columns-hidden = 列，已隐藏 { $count } 列

applications-columns-show = 显示列

applications-columns-show-all = 显示全部列

applications-card-actions = 移动或更改 { $title }

applications-card-due-interview = { $offset ->
        [0] 今天面试
        [1] 明天面试
       *[other] { $date } 面试
    }

applications-card-due-step = { $offset ->
        [0] 今天到期
        [1] 明天到期
       *[other] { $date } 到期
    }

applications-card-overdue = 逾期 { $days } 天

applications-card-last-contact = 上次联系：{ $date }

applications-card-last-touched = 上次更新：{ $date }

applications-card-day-time = { $day } { $time }

applications-card-ask-outcome = 结果如何？

applications-card-age = { $days } 天

applications-card-when-detail = { $when } · { $detail }

applications-card-step-spoken = 下一步：{ $step }，{ $when }

applications-card-round-spoken = 面试：{ $label }，{ $when }

applications-card-round-ask-spoken = 面试：{ $label }，{ $day }。结果如何？

applications-card-posting-closed = 招聘信息已关闭
applications-card-posting-moved = 已迁移
applications-card-posting-maybe-moved = 可能已迁移

applications-card-priority = 优先级：{ $level }

applications-priority-none = 无优先级

applications-priority-urgent = 紧急

applications-priority-high = 高

applications-priority-medium = 中

applications-priority-low = 低

applications-priority-menu = { $title }的优先级



applications-card-ended = { $ending }（止于 { $stage }）

applications-menu-label = 移动 { $title }

applications-menu-move-to = 移至

applications-menu-remove = 移出求职进展

applications-moved = 已将 { $title } 移至 { $stage }

applications-moved-hidden = 已将 { $title } 移至 { $stage }。“{ $column }”列已隐藏。

applications-move-undo = 撤销

applications-move-failed = 无法移动 { $title }。请重试。

applications-undo-failed = 无法将 { $title } 移回。请重试。


applications-removed = 已将 { $title } 从你的求职进展中移除

applications-remove-failed = 无法移除 { $title }。请重试。

applications-interview-title = 面试在什么时候？

applications-interview-for = { $company } 的 { $title }


applications-interview-when-timed = { $date } · { $time }

applications-interview-when-day = { $date } · 时间待定

applications-interview-zone = 时区：{ $zone }

applications-interview-no-time = 时间待定

applications-interview-times = 时间

applications-interview-time-invalid = 请按 { $example } 的格式输入时间。

applications-interview-day-missing = 请选择面试日期。

applications-interview-optional = 可选

applications-interview-round-recruiter = HR 初筛

applications-interview-round-hiring-manager = 用人经理面试

applications-interview-round-technical = 技术面试

applications-interview-round-panel = 多对一面试

applications-interview-round-final = 终面

applications-interview-round = 轮次

applications-interview-round-add = 填写其他轮次名称

applications-interview-round-name = 轮次名称

applications-interview-default-label = 面试

applications-interview-time = 时间

applications-interview-format = 形式

applications-interview-format-video = 视频

applications-interview-format-phone = 电话

applications-interview-format-onsite = 现场

applications-interview-link = 会议链接

applications-interview-link-placeholder = 粘贴会议链接

applications-interview-link-invalid = 请粘贴以 https:// 开头的完整链接。

applications-interview-cancel = 取消

applications-interview-submit = 移至 { $stage }

applications-interview-add-title = 添加面试

applications-interview-edit-title = 编辑面试

applications-interview-edit-submit = 保存面试

applications-interview-delete = 删除面试

applications-interview-outcome = 结果

applications-interview-outcome-none = 暂无

applications-interview-outcome-passed = 已通过

applications-interview-outcome-not-passed = 未通过

applications-interview-outcome-cancelled = 已取消

applications-interview-prompt-people = 面试官是谁
applications-interview-prompt-questions = 要问的问题
applications-interview-prompt-points = 要强调的要点
applications-ws-round-prepare = 面试官是谁、要问的问题、要强调的要点
applications-interview-notes = 备注

applications-interview-failed = 无法保存面试。请重试。
applications-interview-calendar = 添加到日历
applications-interview-calendar-label = 将{ $label }添加到日历
applications-interview-calendar-title = { $label }（{ $company }）
applications-ws-layout-failed = 无法保存工作区布局。请重试。

applications-interview-delete-failed = 无法删除面试。请重试。

applications-interview-delete-confirm = 删除这场面试？
applications-round-no-date = 日期待定
applications-ws-interviews-past = 已结束（{ $count }）
applications-round-prep = { $label }的准备
applications-round-prep-tick = 已准备：{ $item }
applications-prep-skill = 你的 { $skill } 经验
applications-prep-pay = 职级薪酬：{ $band }
applications-prep-company = 了解 { $company }

applications-tabs-label = 求职进展视图

applications-list-head-next = 下一步

applications-list-head-actions = 操作

applications-list-clear = 没有待开始的事项

applications-list-clear-board = 在看板上查看进行中的职位

applications-list-hidden = 已隐藏 · { $title }

applications-list-column-left = 左移

applications-list-column-right = 右移

applications-list-columns-reset = 重置列

applications-upnext-overdue = 已逾期

applications-upnext-day = { $offset ->
        [0] 今天
        [1] 明天
       *[other] { $date }
    }

applications-upnext-interview = 面试：{ $label }

applications-upnext-step = 下一步：{ $step }

applications-upnext-step-when = 当天结束前

applications-upnext-empty = 暂无到期事项。为申请设置下一步或添加面试后，就会显示在这里。

applications-upnext-all-day = 全天

applications-upnext-done-label = 标记为完成：{ $step }

applications-upnext-done = 已完成 · { $step }

applications-upnext-outcome = 过往面试

applications-upnext-outcome-label = { $label }的结果

applications-upnext-outcome-set = { $label }：{ $outcome }

applications-upnext-undo-failed = 无法撤销对 { $title } 的更改。请重试。

applications-month-label = 日历

applications-month-prev = 上个月

applications-month-next = 下个月

applications-month-today = 今天

applications-month-interviews = { $count } 场面试

applications-month-steps = { $count } 项下一步

applications-month-day = { $date }：{ $summary }

applications-month-legend-interview = 面试

applications-month-legend-step = 下一步

applications-month-day-empty = 这天没有安排。

applications-month-failed = 无法加载日历















applications-stage-menu-label = 更改 { $title } 的阶段
applications-stage-star = { $stage }：更改阶段

applications-change-failed = 无法保存对 { $title } 的更改。请重试。
applications-cv-changed = { $title } 的简历已有变化。请先查看，再标记为完成。

applications-posting-closed = 这条招聘信息已于{ $ago }关闭。

applications-posting-closed-undated = 这条招聘信息已关闭。
applications-posting-moved = 这个职位已迁移到该公司新的招聘页面。
applications-posting-moved-unsure = 这个职位可能已迁移到该公司新的招聘页面。
applications-open-moved = 打开新的招聘信息

applications-crossing-reopened = { $days ->
        [0] 这条招聘信息在你申请当天重新发布。
       *[other] 这条招聘信息在你申请 { $days } 天后重新发布。
    }

applications-crossing-pay = { $days ->
        [0] 公布的薪酬区间在你申请当天有变动。
       *[other] 公布的薪酬区间在你申请 { $days } 天后有变动。
    }

applications-crossing-dismiss = 忽略


applications-next-interview-none = 尚未安排面试。

applications-next-interview-all-day = { $date }，全天

applications-next-interview-at = { $date } { $time }

applications-next-interview-meta = { $when } · { $format }

applications-next-interview-join = 加入

applications-next-interview-join-label = 加入 { $label }









applications-next-save = 保存下一步

applications-notes-title = 备注




applications-notes-label = 备注










applications-feed-added = 已加入求职进展

applications-feed-added-at = 加入时阶段：{ $stage }

applications-feed-moved = 移至 { $stage }
applications-feed-undone = 已撤销移至 { $stage }
applications-feed-removed = 已移出求职进展（移出时阶段：{ $stage }）
applications-feed-returned = 已重新加入求职进展
applications-feed-restored = 已重新加入求职进展，阶段：{ $stage }

applications-feed-priority = 优先级已更改

applications-feed-notes = 备注已编辑

applications-feed-next-step = 下一步已更改
# kind=status note="A recorded change: a next step was added; $step is the step, as the person wrote it"
applications-feed-step-added = 已添加下一步：{ $step }
# kind=status note="A recorded change: a next step's words or day changed; $step is the step after the change"
applications-feed-step-edited = 已更改下一步：{ $step }
# kind=status note="A recorded change: a next step was ticked done; $step is the step"
applications-feed-step-done = 已完成：{ $step }
# kind=status note="A recorded change: a next step ticked done was opened again; $step is the step"
applications-feed-step-reopened = 已重新打开下一步：{ $step }
# kind=status note="A recorded change: a next step was removed; $step is the step"
applications-feed-step-removed = 已移除下一步：{ $step }
applications-feed-cv-added = 已添加简历：{ $file }
applications-feed-cv-sent = 简历已标记为已发送：{ $file }
applications-feed-cv-unsent = 简历已标记为未发送：{ $file }
applications-feed-cv-discarded = 已丢弃简历：{ $file }
applications-feed-cv-replaced = 已替换简历：{ $file }
applications-feed-cv-drafted = 已起草简历：{ $file }
applications-feed-cv-chosen = 已选定简历：{ $file }
applications-feed-cv-unchosen = 简历重新待查看：{ $file }
applications-feed-letter-added = 已添加求职信：{ $file }
applications-feed-letter-replaced = 已替换求职信：{ $file }
applications-feed-letter-sent = 求职信已标记为已发送：{ $file }
applications-feed-letter-unsent = 求职信已标记为未发送：{ $file }
applications-feed-letter-discarded = 已丢弃求职信：{ $file }

applications-feed-updated = 已更新


applications-feed-jump-label = 跳转到

applications-feed-jump-month = { $month }，跳转到其他时间点

applications-feed-jump-recent = 最新

applications-feed-jump-applied = 你申请时

applications-feed-jump-interview = 第一次面试

applications-feed-jump-offer = 录用通知

applications-feed-jump-beginning = 最初

applications-feed-jump-comments = { $count } 条评论

applications-comment-label = 评论



applications-comment-author-you = 你

applications-comment-author-agent = 助手应用

applications-comment-edited = 已编辑

applications-comment-edit = 编辑评论

applications-comment-delete-label = 删除评论

applications-comment-delete-confirm = 删除这条评论？

applications-comment-delete = 删除

applications-comment-save = 保存

applications-comment-failed = 无法保存你的评论。请重试。

applications-comment-delete-failed = 无法删除这条评论。请重试。


applications-facts-posting = 招聘信息

applications-facts-interviews = 面试

applications-fact-priority = 优先级

applications-fact-days = 在此阶段

applications-fact-days-value = { $days } 天



applications-fact-starred = 已保存



applications-fact-last-activity = 最近动态




applications-fact-pay = 公布的薪酬区间

applications-fact-pay-none = 未公布


applications-fact-level = 级别





applications-read-posting = 查看招聘信息

applications-interview-add = 添加面试

applications-interview-edit-label = 编辑{ $label }

applications-posting-row = 求职进展

applications-posting-stage = 阶段

applications-posting-since-today = 从今天起

applications-posting-ended = 结束

applications-posting-interview = 面试

applications-posting-next-step = 下一步


applications-posting-due = 截止

applications-posting-due-day = { $offset ->
        [0] 今天
        [1] 明天
       *[other] { $date }
    }

applications-posting-history-title = 求职进展历史

applications-posting-history-interview = { $label }面试













applications-ws-load-failed = 无法加载工作区

applications-ws-next = 下一步



applications-ws-next-add = 添加下一步

applications-ws-next-edit = 编辑下一步：{ $step }

applications-ws-next-due = 截止

applications-ws-next-due-none = 日期待定

applications-ws-next-due-clear = 清除日期
# kind=button note="In a next step's edit, takes the step off the list with nothing kept, for one added by mistake"
applications-ws-next-remove = 移除
applications-ws-next-done-fold = 已完成（{ $count }）
applications-ws-next-delete-label = 删除这一步：{ $step }
applications-ws-next-delete-confirm = 删除这一步？
applications-ws-next-delete = 删除

applications-ws-notes-hint = 写下你已知的情况和见过的人。输入 / 可添加标题、列表和清单。
applications-notes-too-long = 未保存：超出上限 { $over } 个字符。
applications-notes-pictures-left-out = { $count ->
        [one] 图片未保留：笔记只保留文字和链接。
       *[other] { $count } 张图片未保留：笔记只保留文字和链接。
    }
applications-notes-picture = 图片
applications-notes-merged = 这些笔记也在别处被更改过。两个版本都已保留。
applications-notes-versions = 早期版本
applications-notes-versions-loading = 正在读取早期版本…
applications-notes-versions-none = 暂无。每次你回来书写时都会保留一个版本。
applications-notes-versions-failed = 无法读取早期版本。请重试。
applications-notes-version-put-back = 恢复
applications-notes-version-put-back-label = 恢复 { $when } 的版本
applications-notes-version-back = 已恢复 { $when } 的版本。撤销可让页面回到之前的样子。
applications-notes-blocks = 区块
applications-notes-block-text = 文本
applications-notes-block-heading = 标题 { $level }
applications-notes-block-bullets = 项目符号列表
applications-notes-block-numbers = 编号列表
applications-notes-block-checklist = 清单
applications-notes-block-quote = 引用
applications-notes-block-divider = 分隔线
applications-notes-block-none = 没有这个名称的区块。
applications-notes-help = 格式帮助
applications-notes-help-title = 格式
applications-notes-help-lines = 在行首输入
applications-notes-help-words = 文字样式
applications-notes-style-bold = 粗体
applications-notes-style-italic = 斜体
applications-notes-style-strike = 删除线
applications-notes-style-code = 代码
applications-notes-help-slash = 也可以输入 / 按名称选择块。
applications-notes-help-links = 选中文字后按 { $link }，或在其上粘贴链接，即可添加链接。按住 { $key } 并点击链接即可打开。
applications-notes-key-ctrl = Ctrl
applications-notes-key-shift = Shift
applications-notes-help-select = 也可以选中文字，在上方出现的工具栏中选择样式。
applications-notes-bar = 设置所选内容的样式
applications-notes-turn-into = 转换为
applications-notes-turn-into-label = 转换为，当前为{ $block }
applications-notes-style-tip = { $name }（{ $keys }）
applications-notes-link = 链接
applications-notes-link-field = 链接地址
applications-notes-link-placeholder = 粘贴链接
applications-notes-link-remove = 移除链接
applications-notes-link-invalid = 请使用网址或电子邮件地址。
applications-notes-check = { $checked ->
    [yes] 已完成：{ $line }
   *[no] 待办：{ $line }
}

applications-ws-ask-outcome = 结果如何？

applications-feed-title = 动态
applications-feed-empty = 还没有评论或更改。
applications-feed-load-failed = 无法加载动态
applications-feed-fold = { $count } 条更新
applications-comment-placeholder = 记下发生了什么
applications-comment-submit = 发表评论

## “定制你的简历”这一步，以及随职位保存的简历，位于侧栏“求职进展”下方
applications-step-tailor-cv = 定制你的简历
applications-step-review-cv = 查看你的简历
applications-documents-title = 简历和求职信
applications-cv-name = 简历
applications-letter-name = 求职信
applications-cv-add = 添加你自己做的简历
applications-cv-empty = 拖入你的简历
applications-cv-drop = 松开即可添加
applications-cv-open = 打开简历
applications-cv-draft = 简历草稿
applications-cv-draft-waits = 等你查看
applications-cv-draft-open = 打开简历草稿
applications-cv-use = 使用这份简历
applications-cv-use-confirm = { $since ->
        [yes] 这个职位的简历现在是 { $file }。用这份替换它？那一份会被删除。备份中可能仍有副本。
       *[no] 用这份替换 { $file }？那一份会被删除。备份中可能仍有副本。
    }
applications-cv-use-failed = 无法使用这份简历，请重试。
applications-cv-ask-changes = 要求修改
applications-cv-changes-say = { $adds ->
        [no] 告诉你的助手要改什么。它无法在这里添加文件，因此会把简历交给你自行添加。
       *[yes] 告诉你的助手要改什么。新草稿会取代这一份。
    }
applications-cv-changes-sentence = 用 roleband 命令修改职位 { $id } 的简历草稿：{ $company } 的“{ $title }”。
applications-cv-turn = 等你回答
applications-cv-back = 回到对话
applications-cv-back-say = 接着之前的对话，或新开一个。你的助手会找到它为这个职位做的笔记。
applications-cv-back-sentence = 用 roleband 命令继续做我应聘职位 { $id } 的简历：{ $company } 的“{ $title }”。
applications-cv-strong = 有力
applications-cv-thin = 单薄
applications-cv-missing = 缺少
applications-cv-line = 第 { $page } 页，{ $place }
applications-cv-line-page = 第 { $page } 页
applications-cv-page = { $number }
applications-cv-fit = 与这个职位的契合度
applications-cv-score-said = 契合度 { $score }，满分 100
applications-cv-usual-scored = 你平时的简历得 { $score } 分
applications-cv-usual = 你平时的简历
applications-cv-no-score = 还没有评分
applications-cv-ask-notes = 可以在对话里要。
applications-cv-no-notes = 你的助手没有为这份简历留下笔记。
applications-cv-earlier = 这些笔记说的是上一份草稿。
applications-cv-not-checked = 上面的内容无法在这个文件中核对。
applications-cv-draft-soon = 草稿会回到这里
applications-cv-read = 阅读
applications-cv-download = 下载
applications-cv-download-label = 下载简历
applications-cv-ready = 可以发送
applications-documents-mark-sent = { $held ->
        [cv] 标记简历已发送
        [letter] 标记求职信已发送
       *[both] 标记两份已发送
    }
applications-cv-mark-sent-undo = 撤销
applications-cv-discard-label = 丢弃简历
applications-cv-discard-confirm = 丢弃这份简历？备份中可能仍有副本。
applications-cv-discard = 丢弃
applications-cv-close = 关闭简历
applications-cv-no-preview = 这类文件需在制作它的应用中打开。下载后即可阅读。
applications-cv-read-failed = 无法打开简历
applications-cv-download-failed = 无法下载简历。请重试。
applications-cv-add-failed = 无法添加简历。请重试。
applications-cv-discard-failed = 无法丢弃简历。请重试。
applications-cv-sent-failed = 无法将简历标记为已发送。请重试。
applications-cv-unsent-failed = 无法撤销。请重试。
applications-letter-add = 添加你自己写的求职信
applications-letter-empty = 拖入你的求职信
applications-letter-open = 打开求职信
applications-letter-download-label = 下载求职信
applications-letter-discard-label = 丢弃求职信
applications-letter-discard-confirm = 丢弃这封求职信？备份中可能仍有副本。
applications-letter-close = 关闭求职信
applications-letter-read-failed = 无法打开求职信
applications-letter-download-failed = 无法下载求职信。请重试。
applications-letter-add-failed = 无法添加求职信。请重试。
applications-letter-discard-failed = 无法丢弃求职信。请重试。
applications-document-replace = 替换
applications-documents-new-version = 新版本
applications-documents-sent = 已发送
applications-documents-last-sent = 上次发送
applications-documents-history-title = 材料历史
applications-history-day = { $offset ->
        [0] 今天
        [1] 昨天
       *[other] { $date }
    }
applications-documents-history-sent = { $held ->
        [cv] 已发送{ $cv }
        [letter] 已发送{ $letter }
       *[both] 已发送{ $cv }和{ $letter }
    }
applications-documents-history-letter = 求职信
applications-documents-history-ready = 待发送：{ $file }
applications-documents-history-review = 待查看：{ $file }
applications-posting-then = 招聘信息
applications-posting-then-say = { $day } 当天的招聘信息
applications-posting-then-none = 这次申请没有保存招聘信息的副本。
applications-posting-then-no-text = { $day } 当天只知道职位名称。
applications-posting-then-read-failed = 无法打开招聘信息
applications-documents-sent-failed = 无法将它们标记为已发送。请重试。

applications-week-loading = 正在加载本周…
applications-week-load-failed = 无法加载本周
applications-week-span = { $start } 至 { $end }
applications-week-none = 没有变动，也没有到期事项。
applications-week-moved = 本周变动
applications-week-move = 从{ $from }到{ $to }
applications-week-joined = 保存到{ $to }
applications-week-by-assistant = 由你的助手完成
applications-week-entered-label = 本周移入各阶段
applications-week-entered = { $stage } { $count }
applications-week-filter-moved = 移入
applications-week-filter-due = 到期
applications-week-due-steps = 下一步
applications-week-due-interviews = 面试
applications-week-still = 没有变动
applications-week-still-since = { $stage }已 { $days } 天
applications-week-due = 待办到期
applications-week-due-overdue = 已逾期

applications-capture-step-title = 添加下一步
applications-capture-comment-title = 添加评论
applications-capture-save-title = 保存职位
applications-capture-role-meta = { $company } · { $stage }
applications-capture-change = 更改
applications-capture-hint-choose = 选择
applications-capture-loading = 正在加载职位…
applications-capture-role-failed = 无法加载这个职位
applications-capture-find = 查找职位
applications-capture-find-hint = 输入职位名称或公司，在雷达中查找职位。
applications-capture-find-failed = 无法加载职位
applications-capture-matches = 匹配的职位
applications-capture-no-matches = 没有匹配的职位。
applications-capture-board-empty = 求职进展中暂无内容。请先保存一个职位。
applications-capture-saved-already = 这个职位已在求职进展中。
applications-capture-step = 下一步
applications-capture-comment = 评论
applications-capture-due = 截止
applications-capture-due-today = 今天
applications-capture-due-tomorrow = 明天
applications-capture-due-week = 下周
applications-capture-due-pick = 选择日期
applications-capture-failed = 无法保存。请重试。
applications-capture-failed-on = 未能把内容保存到 { $title }。请重试。
applications-capture-cancel = 取消
applications-capture-step-add = 添加步骤
applications-capture-comment-add = 添加评论
applications-capture-save = 保存职位
applications-capture-step-added = 已为 { $title } 添加下一步。
applications-capture-comment-added = 已为 { $title } 添加评论。
applications-capture-saved = 已将 { $title } 保存到求职进展。
applications-menu-add-step = 添加下一步
applications-menu-add-comment = 添加评论
applications-composer-step = 为 { $title } 添加下一步
applications-composer-comment = 为 { $title } 添加评论
applications-feed-round-added = 已添加轮次：{ $label }
applications-feed-round-dated = 轮次已改期：{ $label }
applications-feed-round-cancelled = 轮次已取消：{ $label }
applications-feed-from-calendar = 来自你的日历
applications-feed-from-mail = 来自招聘方邮件
applications-proposals = 对轮次的建议更改
applications-proposal-add = 新轮次：{ $label }，{ $when }
applications-proposal-date = 将 { $label } 改到 { $when }
applications-proposal-cancel = 取消 { $label }
applications-proposal-from-mail = 来自招聘方邮件，由你的助手读取
applications-proposal-from-calendar = 来自你日历中的邀请
applications-proposal-accept = 接受
applications-proposal-dismiss = 暂不
applications-proposal-accept-label = 接受：{ $what }
applications-proposal-dismiss-label = 暂不：{ $what }
