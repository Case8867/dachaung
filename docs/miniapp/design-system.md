# 界面更新记录

继承项目原生四项 tabBar、系统字体、WXML/WXSS、微信原生导航栏与页面结构。本次增强颜色和业务交互，不增加外部字体、图标库、组件库或 Web 运行时。

| 项目 | 采用值 |
| --- | --- |
| 主色 / 选中项 | #006B57，白色文字 |
| 正文 | #172F2B |
| 辅助文字 | #52645F |
| 页面底色 | #EEF3F0 |
| 卡片 | 白底、#C1D3CA 边框、18rpx 圆角 |
| 主按钮 / 选择器 | 至少 96rpx 高，按下与禁用态清晰 |
| 文字 | 正文30rpx，辅助27rpx，标题32–44rpx |
| 安全区 | 原生导航与原生tabBar，页面底部 env(safe-area-inset-bottom) |

公共 `choice-field` 将已有字段转换为微信原生 picker 的滚轮列表，空目录时禁用并提供先选上级的说明。日期、时间和省市区同样用原生 picker。本人和授权对象来自可信资料，不生成任意虚假姓名。聊天保留文本输入，配横向滚动常用语按钮。

新增目录卡片映射 `Hospital.name/address/distanceText`、`Doctor.name/title/department`、`Guide.name/experience/services`。空名录显示空态；失败显示错误与重试；地图故障用notice提示；未核验科室不开预约；AI和聊天演示清楚标识。

tabBar仍使用项目自产本地PNG，生成器为 tools/make-tab-icons.ps1，选中图标同步主色。没有引入新的第三方视觉资产。微信官方组件参考 https://developers.weixin.qq.com/miniprogram/dev/component/picker.html 。

首页将宽定位栏收为品牌主视觉右上角的紧凑定位按钮，保留城市文字并提供至少 96rpx 点击高度。定位页进入时立即请求当前位置，允许随后手动搜索城市/核验医院；定位错误保持可见，搜索和省市区 picker 仍可操作。搜索结果展示类型、名称、城市及地址，长名称可折行。

全部WXML/WXSS经微信工具内置编译器通过，安卓/iPhone及窄屏/大字体视觉表现仍待真机检查；没有把网页预览当作原生验证。
