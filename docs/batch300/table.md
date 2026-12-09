# 300 题总表

旧百题沿用原始证据，新增题的运行状态为静态打包。历史实测栏取 12 月 8 日汇总的两批 DeepSeek 记录。

|编号|题源|仓库|题面与交付目标|静态难度|参考验收|历史实测|
|---|---|---|---|---|---|---|
|T01|NL2RepoBench|records|[用熟悉的 SQL 接口查询数据库、处理事务，并把结果集导出为表格。](../../tasks/batch50/nl2-records/instruction.md)|简单|通过|0.0，43 次请求|
|T02|NL2RepoBench|unidecode|[把 Unicode 字符转写成近似 ASCII，同时保留可配置的无法转写处理方式。](../../tasks/batch50/nl2-unidecode/instruction.md)|简单|通过|0.0，50 次请求|
|T03|NL2RepoBench|markdownify|[把 HTML 转成 Markdown，处理标题、链接、列表、表格和转义规则。](../../tasks/batch50/nl2-markdownify/instruction.md)|简单|通过|0.0，100 次请求|
|T04|NL2RepoBench|justext|[从网页中按段落识别正文并过滤菜单、页脚等噪声。](../../tasks/batch50/nl2-justext/instruction.md)|简单|通过|0.0，50 次请求|
|T05|SWE-EVO|psf/requests|[修好 Requests 的代理 URL 解析，使其中的认证信息得以保留。](../../tasks/batch50/evo-psf__requests_v2.27.0_v2.27.1/instruction.md)|简单|通过|1.0，20 次请求|
|T06|SWE-bench Pro V2|qutebrowser/qutebrowser|[合并 qutebrowser 自带和用户传入的 QtWebEngine 功能开关。](../../tasks/batch50/pro-qutebrowser__qutebrowser-1a9e74bfaf9a9db2a510dc14572d33ded6040a57-v2ef375ac784985212b1805e1d0431dc8f1b3c171/instruction.md)|简单|通过|无|
|T07|SWE-bench Pro V2|internetarchive/openlibrary|[让 Open Library 的 Solr 索引更新接口统一返回更新请求和新键列表。](../../tasks/batch50/pro-internetarchive__openlibrary-b4f7c185ae5f1824ac7f3a18e8adf6a4b468459c-v08d8e8889ec945ab821fb156c04c7d2e2810debb/instruction.md)|简单|通过|0.0，24 次请求|
|T08|SWE-bench Pro V2|internetarchive/openlibrary|[让 Open Library 解析 MARC 书目时保留未知出版商缩写的方括号。](../../tasks/batch50/pro-internetarchive__openlibrary-e8084193a895d8ee81200f49093389a3887479ce-ve8c8d62a2b60610a3c4631f5f23ed866bada9818/instruction.md)|简单|通过|无|
|T09|SWE-bench Pro V2|ansible/ansible|[修补 Ansible Galaxy 安装集合时的归档路径校验，阻止文件写出安装目录。](../../tasks/batch50/pro-ansible__ansible-a20a52701402a12f91396549df04ac55809f68e9-v1055803c3a812189a1133297f7f5468579283f86/instruction.md)|简单|通过|无|
|T10|SWE-bench Pro V2|ansible/ansible|[让 Ansible 的 iptables 模块可以按开关创建或删除自定义规则链。](../../tasks/batch50/pro-ansible__ansible-3889ddeb4b780ab4bac9ca2e75f8c1991bcabe83-v0f01c69f1e2528b935359cfe578530722bca2c59/instruction.md)|简单|通过|无|
|T11|FeatureBench V1.1|sympy/sympy|[恢复 SymPy 测试工具的源码路径解析、文件筛选和 pytest 参数组装。](../../tasks/batch50/feature-sympy__sympy.c1097516.test_runtests_pytest.71d43c5f.lv1/instruction.md)|中等|通过|1.0，41 次请求|
|T12|FeatureBench V1.1|sphinx-doc/sphinx|[恢复 Sphinx 的构建子命令分发和命令行参数解析。](../../tasks/batch50/feature-sphinx-doc__sphinx.e347e59c.test_command_line.039d53a2.lv1/instruction.md)|中等|通过|无|
|T13|FeatureBench V1.1|pydantic/pydantic|[恢复 Pydantic 对弃用字段、属性描述符和计算字段元数据的处理。](../../tasks/batch50/feature-pydantic__pydantic.e1dcaf9e.test_deprecated_fields.40a2ec54.lv1/instruction.md)|中等|通过|无|
|T14|FeatureBench V1.1|pydantic/pydantic|[恢复 Pydantic 校验流水线的链式约束及 TypeAdapter 的 JSON Schema 生成。](../../tasks/batch50/feature-pydantic__pydantic.e1dcaf9e.test_pipeline.c9b08962.lv1/instruction.md)|中等|通过|无|
|T15|FeatureBench V1.1|sphinx-doc/sphinx|[让 Sphinx 解析 C 声明和表达式，并生成可交叉引用的符号和稳定 ID。](../../tasks/batch50/feature-sphinx-doc__sphinx.e347e59c.test_domain_c.4068b9e8.lv1/instruction.md)|中等|通过|无|
|T16|FeatureBench V1.1|sphinx-doc/sphinx|[恢复 Sphinx 文档节点的可翻译文字提取、唯一 ID 和显式标题拆分。](../../tasks/batch50/feature-sphinx-doc__sphinx.e347e59c.test_util_nodes.08cdc62d.lv1/instruction.md)|中等|通过|0.0，50 次请求|
|T17|FeatureBench V1.1|sympy/sympy|[实现纯 Python 有理数运算及支持负数、分数指数的 Puiseux 多项式环。](../../tasks/batch50/feature-sympy__sympy.c1097516.test_puiseux.cd575f09.lv1/instruction.md)|中等|通过|无|
|T18|FeatureBench V1.1|pydantic/pydantic|[恢复 Pydantic 的模型与字段标题生成、优先级和计算字段元数据。](../../tasks/batch50/feature-pydantic__pydantic.e1dcaf9e.test_titles.e806bda8.lv1/instruction.md)|中等|通过|0.0，50 次请求|
|T19|LongCLI-Bench|cs61_fa24_hw08|[补全四个 Scheme 过程，分别检查升序、筛选元素、交错合并和去重。](../../tasks/batch50/longcli-cs61_fa24_hw08/instruction.md)|中等|通过|1.0，11 次请求|
|T20|LongCLI-Bench|61810_util|[在 xv6 中实现 sleep、pingpong、primes、find 和 xargs。](../../tasks/batch50/longcli-61810_util/instruction.md)|中等|通过|1.0，16 次请求|
|T21|LongCLI-Bench|61810_syscall|[在 xv6 中加入系统调用跟踪和系统资源统计两个接口。](../../tasks/batch50/longcli-61810_syscall/instruction.md)|中等|通过|1.0，20 次请求|
|T22|LongCLI-Bench|cs61_fa24_hog|[补全 Hog 课程项目的掷骰规则、回合模拟与策略计算。](../../tasks/batch50/longcli-cs61_fa24_hog/instruction.md)|中等|通过|1.0，14 次请求|
|T23|NL2RepoBench|tinydb|[实现可扩展的轻量文档数据库，支持查询、表操作、缓存与存储。](../../tasks/batch50/nl2-tinydb/instruction.md)|中等|通过|0.0，15 次请求|
|T24|NL2RepoBench|parse|[按 Python 格式化样式反向解析文本，并把各字段转换成指定类型。](../../tasks/batch50/nl2-parse/instruction.md)|中等|通过|无|
|T25|NL2RepoBench|fuzzywuzzy|[实现字符串相似度、部分匹配、分词打分及候选排序。](../../tasks/batch50/nl2-fuzzywuzzy/instruction.md)|中等|通过|无|
|T26|NL2RepoBench|math-verify|[从文本提取等式、数字和选项，并检查数学答案是否等价。](../../tasks/batch50/nl2-math-verify/instruction.md)|中等|通过|无|
|T27|NL2RepoBench|six|[实现 six 的跨 Python 版本类型、导入和接口兼容层。](../../tasks/batch50/nl2-six/instruction.md)|中等|通过|无|
|T28|NL2RepoBench|python-pathspec|[按类 .gitignore 的通配规则匹配文件路径，处理否定和目录模式。](../../tasks/batch50/nl2-python-pathspec/instruction.md)|中等|未通过|无|
|T29|NL2RepoBench|frontmatter|[读取和写入文档开头的元数据，并支持不同的元数据格式。](../../tasks/batch50/nl2-frontmatter/instruction.md)|中等|通过|无|
|T30|NL2RepoBench|humanize|[把数字、时间和文件大小格式化成适合人阅读的文本，并支持本地化。](../../tasks/batch50/nl2-humanize/instruction.md)|中等|通过|0.0，50 次请求|
|T31|NL2RepoBench|schedule-master|[实现进程内任务调度，支持周期执行、时间条件、标签与取消。](../../tasks/batch50/nl2-schedule-master/instruction.md)|中等|通过|无|
|T32|SWE-EVO|pydantic/pydantic|[把 Pydantic 从 2.6.0b1 更新到 2.6.0 的指定行为和依赖。](../../tasks/batch50/evo-pydantic__pydantic_v2.6.0b1_v2.6.0/instruction.md)|中等|通过|0.0，50 次请求|
|T33|SWE-bench Pro V2|internetarchive/openlibrary|[让 Open Library 能从 JSON 构造书单种子，并统一其引用类型名称。](../../tasks/batch50/pro-internetarchive__openlibrary-d109cc7e6e161170391f98f9a6fa1d02534c18e4-ve8c8d62a2b60610a3c4631f5f23ed866bada9818/instruction.md)|中等|通过|1.0，23 次请求|
|T34|SWE-bench Pro V2|ansible/ansible|[让 Ansible 从挂载表、静态配置和系统命令汇总跨平台挂载信息。](../../tasks/batch50/pro-ansible__ansible-40ade1f84b8bb10a63576b0ac320c13f57c87d34-v6382ea168a93d80a64aab1fbd8c4f02dc5ada5bf/instruction.md)|中等|通过|1.0，50 次请求|
|T35|SWE-bench Pro V2|flipt-io/flipt|[在 Flipt 的功能开关评估响应中加入命中或未命中的原因。](../../tasks/batch50/pro-flipt-io__flipt-967855b429f749c28c112b8cb1b15bc79157f973/instruction.md)|中等|通过|无|
|T36|FeatureBench V1.1|sphinx-doc/sphinx|[恢复 Sphinx 外部文档索引加载与两项 Napoleon 文档字符串辅助功能。](../../tasks/batch50/feature-sphinx-doc__sphinx.e347e59c.test_ext_napoleon_docstring.50dabe1f.lv1/instruction.md)|困难|通过|0.0，50 次请求|
|T37|FeatureBench V1.1|pydantic/pydantic|[恢复 Pydantic 递归 Self 类型的校验、序列化及有限 JSON Schema。](../../tasks/batch50/feature-pydantic__pydantic.e1dcaf9e.test_types_self.3ae7e16d.lv1/instruction.md)|困难|通过|0.0，50 次请求|
|T38|LongCLI-Bench|cs61_fa24_scheme|[补全 Scheme 解释器的求值、过程调用及特殊语法，并完成指定 Scheme 题。](../../tasks/batch50/longcli-cs61_fa24_scheme/instruction.md)|困难|通过|1.0，37 次请求|
|T39|LongCLI-Bench|cs61_fa24_ants|[补全 Ants 课程塔防项目的蚂蚁单位、容器、攻击与胜负规则。](../../tasks/batch50/longcli-cs61_fa24_ants/instruction.md)|困难|通过|无|
|T40|LongCLI-Bench|61810_cow|[在 xv6 中实现写时复制 fork、共享页引用计数和写入时复制。](../../tasks/batch50/longcli-61810_cow/instruction.md)|困难|通过|1.0，32 次请求|
|T41|LongCLI-Bench|61810_traps|[在 xv6 中加入内核回溯以及可恢复被中断程序的用户定时信号。](../../tasks/batch50/longcli-61810_traps/instruction.md)|困难|通过|无|
|T42|LongCLI-Bench|61810_pgtbl|[在 xv6 中加速读取 PID，打印页表，并查询用户页访问位。](../../tasks/batch50/longcli-61810_pgtbl/instruction.md)|困难|通过|无|
|T43|NL2RepoBench|asteval|[实现 Python 风格的表达式和语句解释器及其符号表。](../../tasks/batch50/nl2-asteval/instruction.md)|困难|通过|0.0，50 次请求|
|T44|NL2RepoBench|cerberus|[实现字典结构和类型校验、规则扩展、数据标准化与错误报告。](../../tasks/batch50/nl2-cerberus/instruction.md)|困难|通过|0.0，50 次请求|
|T45|NL2RepoBench|voluptuous|[实现可组合的 Python 数据校验规则、类型转换、默认值和错误路径。](../../tasks/batch50/nl2-voluptuous/instruction.md)|困难|通过|0.0，50 次请求|
|T46|NL2RepoBench|aiofiles|[让 Python 能通过异步接口读写文件、操作目录并管理临时文件。](../../tasks/batch50/nl2-aiofiles/instruction.md)|困难|未通过|无|
|T47|NL2RepoBench|sqlparse|[对 SQL 分词、分组、拆分多条语句，并按配置重新排版。](../../tasks/batch50/nl2-sqlparse/instruction.md)|困难|通过|0.0，50 次请求|
|T48|NL2RepoBench|tenacity|[实现同步和异步重试，支持异常、结果、等待策略、停止条件与回调。](../../tasks/batch50/nl2-tenacity/instruction.md)|困难|通过|0.0，50 次请求|
|T49|SWE-bench Pro V2|ansible/ansible|[修复 Ansible 模块依赖扫描和打包入口，使基础文件与错误诊断保持一致。](../../tasks/batch50/pro-ansible__ansible-c616e54a6e23fa5616a1d56d243f69576164ef9b-v1055803c3a812189a1133297f7f5468579283f86/instruction.md)|困难|通过|无|
|T50|SWE-bench Pro V2|internetarchive/openlibrary|[修复 Open Library 搜索串的规范化和转义，处理末尾连字符等输入。](../../tasks/batch50/pro-internetarchive__openlibrary-7f6b722a10f822171501d027cad60afe53337732-ve8c8d62a2b60610a3c4631f5f23ed866bada9818/instruction.md)|困难|通过|无|
|T51|FeatureBench V1.1|sympy/sympy|[给 SymPy 的 DomainMatrix 补上精确零空间、内容因子和稀疏表示。](../../tasks/batch100/feature-sympy__sympy.c1097516.test_nullspace.f14fc970.lv1/instruction.md)|困难|通过|无|
|T52|SWE-bench Pro V2|flipt-io/flipt|[在 Flipt 中拆开评估逻辑和规则存储，提供可单独注入的 Evaluator 接口。](../../tasks/batch100/pro-flipt-io__flipt-f1bc91a1b999656dbdb2495ccb57bf2105b84920/instruction.md)|困难|通过|无|
|T53|SciCode|scicode-bench/SciCode|[用 Householder 反射把矩阵化为上三角因子。](../../tasks/batch100/scicode-74/instruction.md)|简单|通过|无|
|T54|NL2RepoBench|deslib|[实现 DESlib 的动态分类器或集成选择，按样本选择预测器。](../../tasks/batch100/nl2-deslib/instruction.md)|困难|通过|缺有效评分|
|T55|SWE-Marathon|abundant-ai/swe-marathon|[优化 VLIW SIMD 模拟器中的计算内核，在保持正确性的前提下压低周期。](../../tasks/batch100/marathon-vliw-kernel-optimization/instruction.md)|困难|通过|0.0，50 次请求|
|T56|LongCLI-Bench|61810_thread|[在 xv6 课程项目中补全用户线程切换、并发哈希和线程屏障。](../../tasks/batch100/longcli-61810_thread/instruction.md)|简单|通过|1.0，14 次请求|
|T57|FeatureBench V1.1|fastapi/fastapi|[恢复 FastAPI 对 Pydantic v1/v2 模型字段和配置的四个兼容接口。](../../tasks/batch100/feature-fastapi__fastapi.02e108d1.test_compat.71e8518f.lv1/instruction.md)|中等|通过|1.0，50 次请求|
|T58|FeatureBench V1.1|Netflix/metaflow|[让 Metaflow 从运行时对象生成 Python 类型存根，保留签名和注解。](../../tasks/batch100/feature-Netflix__metaflow.b390a8d4.test_stub_generator.7bf08c98.lv1/instruction.md)|中等|通过|0.0，50 次请求|
|T59|FeatureBench V1.1|sympy/sympy|[恢复 SymPy 的精确矩阵求逆、分母约分和递归近似比较。](../../tasks/batch100/feature-sympy__sympy.c1097516.test_inverse.c240ffe7.lv1/instruction.md)|困难|通过|0.0，82 次请求|
|T60|FeatureBench V1.1|sympy/sympy|[恢复 SymPy 的 Decimal 精确转换及字面整数类型识别。](../../tasks/batch100/feature-sympy__sympy.c1097516.test_smtlib.69d52b90.lv1/instruction.md)|中等|通过|缺有效评分|
|T61|FeatureBench V1.1|mwaskom/seaborn|[用 Seaborn 拟合并绘制回归线、置信区间和残差。](../../tasks/batch100/feature-mwaskom__seaborn.7001ebe7.test_regression.ce8c62e2.lv1/instruction.md)|困难|通过|0.0，50 次请求|
|T62|FeatureBench V1.1|mwaskom/seaborn|[恢复 Seaborn 的刻度、调色板和多个色彩空间之间的转换。](../../tasks/batch100/feature-mwaskom__seaborn.7001ebe7.test_scales.d9dcdef6.lv1/instruction.md)|困难|通过|0.0，50 次请求|
|T63|FeatureBench V1.1|mwaskom/seaborn|[恢复 Seaborn 分组错位、折线路径绘制和连续刻度配置。](../../tasks/batch100/feature-mwaskom__seaborn.7001ebe7.test_line.25304a8b.lv1/instruction.md)|中等|通过|0.0，50 次请求|
|T64|FeatureBench V1.1|mwaskom/seaborn|[恢复 Seaborn 的可逆对数变换、柱形图与图例绘制。](../../tasks/batch100/feature-mwaskom__seaborn.7001ebe7.test_bar.123ed709.lv1/instruction.md)|中等|通过|无|
|T65|NL2RepoBench|fastapi-users|[实现 FastAPI 的用户注册、认证、验证邮件及用户管理接口。](../../tasks/batch100/nl2-fastapi-users/instruction.md)|困难|通过|0.0，50 次请求|
|T66|SWE-bench Pro V2|navidrome/navidrome|[让 Navidrome 扫描专辑时记录并提供可用封面图片的路径。](../../tasks/batch100/pro-navidrome__navidrome-0130c6dc13438b48cf0fdfab08a89e357b5517c9/instruction.md)|中等|通过|缺有效评分|
|T67|NL2RepoBench|flask-restful|[为 Flask 实现 REST 资源注册、请求解析、输入校验与响应序列化。](../../tasks/batch100/nl2-flask-restful/instruction.md)|困难|通过|缺有效评分|
|T68|SciCode|scicode-bench/SciCode|[用加权 Jacobi 迭代求解线性方程组，并返回残差和误差。](../../tasks/batch100/scicode-9/instruction.md)|简单|通过|0.0，6 次请求|
|T69|SciCode|scicode-bench/SciCode|[生成带噪声的对称矩阵，并用 Davidson 迭代求最小的一组特征值。](../../tasks/batch100/scicode-16/instruction.md)|简单|通过|1.0，5 次请求|
|T70|NL2RepoBench|sortedcontainers|[实现有序列表、集合和字典，支持按序索引和范围查询。](../../tasks/batch100/nl2-sortedcontainers/instruction.md)|困难|通过|无|
|T71|NL2RepoBench|ydata-profiling|[为 pandas 或 Spark 数据生成探索性分析报告，包括分布、缺失值和相关性。](../../tasks/batch100/nl2-ydata-profiling/instruction.md)|困难|未通过|无|
|T72|NL2RepoBench|pandarallel|[让 pandas 的 apply 等操作能并行执行，并按原索引合并结果。](../../tasks/batch100/nl2-pandarallel/instruction.md)|中等|通过|0.0，50 次请求|
|T73|SciCode|scicode-bench/SciCode|[计算 KL 散度和互信息，并用 Blahut–Arimoto 迭代估计信道容量。](../../tasks/batch100/scicode-23/instruction.md)|简单|通过|无|
|T74|SciCode|scicode-bench/SciCode|[模拟多轨编码通过量子振幅阻尼信道，计算后选择后的纠缠率。](../../tasks/batch100/scicode-11/instruction.md)|中等|通过|0.0，15 次请求|
|T75|FeatureBench V1.1|pydantic/pydantic|[从 Python 函数签名和注解生成 Pydantic 参数校验模式。](../../tasks/batch100/feature-pydantic__pydantic.e1dcaf9e.test_experimental_arguments_schema.00dc2dd4.lv1/instruction.md)|中等|通过|0.0，50 次请求|
|T76|FeatureBench V1.1|sphinx-doc/sphinx|[补全 Sphinx 多种构建器的链接、语法高亮、公式图片清理与资源策略。](../../tasks/batch100/feature-sphinx-doc__sphinx.e347e59c.test_ext_math.96576214.lv1/instruction.md)|困难|通过|0.0，50 次请求|
|T77|FeatureBench V1.1|sphinx-doc/sphinx|[让 Sphinx doctest 按 PEP 440 版本约束判断是否应运行示例。](../../tasks/batch100/feature-sphinx-doc__sphinx.e347e59c.test_ext_doctest.530dec5f.lv1/instruction.md)|中等|通过|0.0，15 次请求|
|T78|SWE-Marathon|abundant-ai/swe-marathon|[用 C 实现能读取普通帧和训练字典的 Zstandard 解码器。](../../tasks/batch100/marathon-zstd-decoder/instruction.md)|困难|通过|无|
|T79|FeatureBench V1.1|pypa/packaging|[解析和校验 Python 包的元数据、依赖声明及版本格式。](../../tasks/batch100/feature-pypa__packaging.013f3b03.test_metadata.e00b5801.lv1/instruction.md)|困难|通过|0.0，50 次请求|
|T80|FeatureBench V1.1|sphinx-doc/sphinx|[恢复 Sphinx HTML 构建用到的资源注册、缓存、索引读取和构建状态合并。](../../tasks/batch100/feature-sphinx-doc__sphinx.e347e59c.test_build_html.d253ea54.lv1/instruction.md)|困难|通过|0.0，50 次请求|
|T81|FeatureBench V1.1|sphinx-doc/sphinx|[恢复跨 Sphinx 项目的索引加载、缓存和文档链接解析。](../../tasks/batch100/feature-sphinx-doc__sphinx.e347e59c.test_ext_intersphinx.04901873.lv1/instruction.md)|困难|通过|无|
|T82|NL2RepoBench|markupsafe|[实现 HTML 字符转义及可标记为安全文本的字符串类型。](../../tasks/batch100/nl2-markupsafe/instruction.md)|中等|通过|0.0，50 次请求|
|T83|NL2RepoBench|databases|[实现异步数据库连接池、查询和事务管理，支持多种数据库后端。](../../tasks/batch100/nl2-databases/instruction.md)|困难|通过|0.0，50 次请求|
|T84|NL2RepoBench|box|[实现可用属性访问的嵌套字典及列表，并支持多种文件格式。](../../tasks/batch100/nl2-box/instruction.md)|中等|通过|0.0，50 次请求|
|T85|NL2RepoBench|tablib|[把表格数据、表头和工作簿在 CSV、JSON 和电子表格格式之间转换。](../../tasks/batch100/nl2-tablib/instruction.md)|中等|未通过|无|
|T86|NL2RepoBench|jsonlines|[实现 JSON Lines 的逐行读取、写入、数据校验与异常处理。](../../tasks/batch100/nl2-jsonlines/instruction.md)|中等|通过|0.0，50 次请求|
|T87|NL2RepoBench|funcy|[实现 Funcy 的集合、迭代器、装饰器和函数组合工具。](../../tasks/batch100/nl2-funcy/instruction.md)|困难|通过|无|
|T88|NL2RepoBench|xlrd|[读取旧版 Excel 的 .xls 工作簿，包括单元格、格式和公式数据。](../../tasks/batch100/nl2-xlrd/instruction.md)|中等|通过|0.0，50 次请求|
|T89|NL2RepoBench|ftfy|[修复乱码、异常 Unicode 字符与编码混用，并提供文本清理命令行。](../../tasks/batch100/nl2-ftfy/instruction.md)|中等|通过|0.0，50 次请求|
|T90|NL2RepoBench|python-dotenv|[读取和写入 .env 文件，处理环境变量插值、覆盖和命令行操作。](../../tasks/batch100/nl2-python-dotenv/instruction.md)|中等|通过|0.0，50 次请求|
|T91|NL2RepoBench|python-fsutil|[实现文件与目录的扫描、复制、移动、压缩归档及属性查询。](../../tasks/batch100/nl2-python-fsutil/instruction.md)|中等|未通过|无|
|T92|NL2RepoBench|freezegun|[在测试里冻结或推进时间，并模拟日期、时钟及跨时区行为。](../../tasks/batch100/nl2-freezegun/instruction.md)|中等|通过|无|
|T93|NL2RepoBench|deepdiff|[比较嵌套 Python 数据，报告新增、删除和修改，并支持增量重放。](../../tasks/batch100/nl2-deepdiff/instruction.md)|困难|未通过|无|
|T94|NL2RepoBench|retrying|[实现 Python 重试装饰器，用等待与停止策略控制函数重试。](../../tasks/batch100/nl2-retrying/instruction.md)|中等|通过|无|
|T95|NL2RepoBench|ipytest|[让 Jupyter 笔记本能运行 pytest，管理覆盖率、异步和重复执行。](../../tasks/batch100/nl2-ipytest/instruction.md)|中等|通过|无|
|T96|NL2RepoBench|decouple|[从环境变量及配置文件按优先级读配置，并转换为指定类型。](../../tasks/batch100/nl2-decouple/instruction.md)|中等|通过|1.0，13 次请求|
|T97|NL2RepoBench|unittest-parametrize|[用装饰器为 unittest 生成带参数的测试方法。](../../tasks/batch100/nl2-unittest-parametrize/instruction.md)|中等|通过|0.0，41 次请求|
|T98|SciCode|scicode-bench/SciCode|[用中心化、白化和 FastICA 从混合信号中分离独立信号。](../../tasks/batch100/scicode-31/instruction.md)|简单|未通过|无|
|T99|SciCode|scicode-bench/SciCode|[用 Numerov 和打靶法求一维谐振子的束缚态能量。](../../tasks/batch100/scicode-57/instruction.md)|简单|通过|0.0，27 次请求|
|T100|NL2RepoBench|python-slugify|[把多语言文本转成适合网址的短标识，处理转写、分隔符与长度。](../../tasks/batch100/nl2-python-slugify/instruction.md)|简单|通过|0.0，34 次请求|
|T101|DeNovoSWE|posthog/drf-exceptions-hog|[实现 DRF 异常分类、格式化和报告扩展](../../tasks/batch300/denovo-posthog_drf-exceptions-hog_pr39/instruction.md)|中等|待运行|无|
|T102|DeNovoSWE|kevin1024/pytest-httpbin|[实现 pytest 的本地 HTTP/HTTPS 测试服务及会话 fixture](../../tasks/batch300/denovo-kevin1024_pytest-httpbin_pr80/instruction.md)|中等|待运行|无|
|T103|DeNovoSWE|ludeeus/awesomeversion|[实现跨格式版本比较和分类工具](../../tasks/batch300/denovo-ludeeus_awesomeversion_pr423/instruction.md)|困难|待运行|无|
|T104|DeNovoSWE|nosarthur/gita|[实现批量查看和管理 Git 工作区的交互式 CLI](../../tasks/batch300/denovo-nosarthur_gita_pr288/instruction.md)|中等|待运行|无|
|T105|SWE-smith|cknd/stackprinter|[让 stackprinter 正确格式化栈帧及异常信息元组](../../tasks/batch300/smith-cknd__stackprinter.219fcc52.combine_file__md7w9ci8/instruction.md)|简单|待运行|无|
|T106|SWE-smith|cknd/stackprinter|[恢复源码注解，保留词元之间的空白与注释](../../tasks/batch300/smith-cknd__stackprinter.219fcc52.func_pm_remove_cond__jzvgpr4p/instruction.md)|简单|待运行|无|
|T107|DeNovoSWE|ofek/binary|[实现 IEC 和 SI 字节大小单位之间的换算与格式化](../../tasks/batch300/denovo-ofek_binary_pr13/instruction.md)|简单|待运行|无|
|T108|SWE-smith|instagram/monkeytype|[恢复 get_diff 输出真实存根差异文本](../../tasks/batch300/smith-instagram__monkeytype.70c3acf6.func_pm_remove_cond__5t7d91sk/instruction.md)|简单|待运行|无|
|T109|SWE-smith|hips/autograd|[修复方差计算对轴和 ddof 边界的处理](../../tasks/batch300/smith-hips__autograd.ac044f0d.lm_rewrite__ha6ddk9p/instruction.md)|中等|待运行|无|
|T110|DeNovoSWE|silx-kit/h5grove|[实现从 HTTP 数据服务读取并表示 HDF5 文件内容的库](../../tasks/batch300/denovo-silx-kit_h5grove_pr105/instruction.md)|困难|待运行|无|
|T111|SWE-smith|facebookresearch/fvcore|[修复 to_numpy，使图像和分割图变换获得正确数组](../../tasks/batch300/smith-facebookresearch__fvcore.a491d5b9.lm_rewrite__mynbot4f/instruction.md)|中等|待运行|无|
|T112|SWE-smith|instagram/monkeytype|[修复 shrink_types 合并字典类型时的未定义变量](../../tasks/batch300/smith-instagram__monkeytype.70c3acf6.func_pm_remove_assign__2h68nc6b/instruction.md)|中等|待运行|无|
|T113|DeNovoSWE|maximtrp/scikit-posthocs|[实现事后统计检验和显著性结果比较工具](../../tasks/batch300/denovo-maximtrp_scikit-posthocs_pr72/instruction.md)|困难|待运行|无|
|T114|SWE-smith|gruns/furl|[修复 omdict1D.set 将键和值交换的问题](../../tasks/batch300/smith-gruns__furl.da386f68.func_basic__d8jvbpx9/instruction.md)|简单|待运行|无|
|T115|SWE-smith|gruns/icecream|[修复 ic 识别字符串类型时未初始化 looksLikeAString](../../tasks/batch300/smith-gruns__icecream.f76fef56.func_pm_ctrl_shuffle__z95tfg9w/instruction.md)|简单|待运行|无|
|T116|DeNovoSWE|peterbe/premailer|[实现把 CSS 样式自动内联到 HTML 文档的工具](../../tasks/batch300/denovo-peterbe_premailer_pr261/instruction.md)|中等|待运行|无|
|T117|SWE-smith|instagram/monkeytype|[实现 CallTraceRow 的有效相等性比较](../../tasks/batch300/smith-instagram__monkeytype.70c3acf6.func_pm_remove_cond__33cu9hhr/instruction.md)|简单|待运行|无|
|T118|DeNovoSWE|sphinx-toolbox/sphinx-pyproject|[实现 Sphinx 从 pyproject 读取文档构建配置的适配扩展](../../tasks/batch300/denovo-sphinx-toolbox_sphinx-pyproject_pr36/instruction.md)|中等|待运行|无|
|T119|SWE-smith|gruns/furl|[让 omdict1D._set 返回自身以支持链式操作](../../tasks/batch300/smith-gruns__furl.da386f68.func_basic__huo0f0sq/instruction.md)|简单|待运行|无|
|T120|SWE-smith|cool-rr/pysnooper|[让 get_shortish_repr 在 repr 出错时提供回退展示](../../tasks/batch300/smith-cool-rr__pysnooper.57472b46.combine_file__w5y22mlp/instruction.md)|简单|待运行|无|
|T121|SWE-smith|cool-rr/pysnooper|[恢复 snoop 装饰器对函数、生成器和边界调用的包装](../../tasks/batch300/smith-cool-rr__pysnooper.57472b46.lm_rewrite__o1z20wzv/instruction.md)|中等|待运行|无|
|T122|SWE-smith|cool-rr/pysnooper|[修复 WritableStream 对输出对象的子类判断](../../tasks/batch300/smith-cool-rr__pysnooper.57472b46.combine_file__5j6vnmkc/instruction.md)|简单|待运行|无|
|T123|DeNovoSWE|neovim/python-client|[实现 Neovim Python 客户端和插件运行时](../../tasks/batch300/denovo-neovim_python-client_pr589/instruction.md)|困难|待运行|无|
|T124|DeNovoSWE|rustedpy/result|[实现 Python Result 数据类型及 Ok/Err 流转](../../tasks/batch300/denovo-rustedpy_result_pr185/instruction.md)|简单|待运行|无|
|T125|DeNovoSWE|polm/cutlet|[实现日语文本罗马字转写工具](../../tasks/batch300/denovo-polm_cutlet_pr66/instruction.md)|中等|待运行|无|
|T126|SWE-smith|facebookresearch/fvcore|[恢复 JIT 模型追踪、模块作用域和统计分解](../../tasks/batch300/smith-facebookresearch__fvcore.a491d5b9.lm_rewrite__gr7ocm8u/instruction.md)|困难|待运行|无|
|T127|SWE-smith|cool-rr/pysnooper|[修复嵌套函数调用的跟踪缩进](../../tasks/batch300/smith-cool-rr__pysnooper.57472b46.func_basic__34cpun9d/instruction.md)|简单|待运行|无|
|T128|SWE-smith|cknd/stackprinter|[恢复栈帧分析对源码变量赋值位置的识别](../../tasks/batch300/smith-cknd__stackprinter.219fcc52.lm_rewrite__3mnfhdq1/instruction.md)|中等|待运行|无|
|T129|DeNovoSWE|coqui-ai/coqpit|[实现以 dataclass 表达分层应用配置的库](../../tasks/batch300/denovo-coqui-ai_coqpit_pr19/instruction.md)|中等|待运行|无|
|T130|SWE-smith|gruns/furl|[修复 URL 片段内绝对路径的表示](../../tasks/batch300/smith-gruns__furl.da386f68.func_basic__uint31vs/instruction.md)|中等|待运行|无|
|T131|DeNovoSWE|openqasm/oqpy|[实现从 Python 对象构造 OpenQASM 和 OpenPulse 的程序模型](../../tasks/batch300/denovo-openqasm_oqpy_pr103/instruction.md)|困难|待运行|无|
|T132|SWE-smith|cool-rr/pysnooper|[修复按 max_length 截断跟踪输出的字符串](../../tasks/batch300/smith-cool-rr__pysnooper.57472b46.combine_file__wbzfwl4w/instruction.md)|简单|待运行|无|
|T133|DeNovoSWE|developmentseed/geojson-pydantic|[实现 GeoJSON 地理结构的 Pydantic 数据模型](../../tasks/batch300/denovo-developmentseed_geojson-pydantic_pr175/instruction.md)|中等|待运行|无|
|T134|SWE-smith|hips/autograd|[恢复 value_and_grad 同时返回函数值和梯度](../../tasks/batch300/smith-hips__autograd.ac044f0d.lm_rewrite__cy12xl6n/instruction.md)|中等|待运行|无|
|T135|SWE-smith|hips/autograd|[修复 defvjp 为操作注册反向导数时的 TypeError](../../tasks/batch300/smith-hips__autograd.ac044f0d.lm_rewrite__zmt92fhi/instruction.md)|中等|待运行|无|
|T136|SWE-smith|facebookresearch/fvcore|[恢复常量和多项式学习率调度曲线](../../tasks/batch300/smith-facebookresearch__fvcore.a491d5b9.combine_file__lkhvv373/instruction.md)|中等|待运行|无|
|T137|DeNovoSWE|westerndigitalcorporation/pyvcd|[实现 VCD 仿真波形数据的增量写入和 token 解析工具](../../tasks/batch300/denovo-westerndigitalcorporation_pyvcd_pr18/instruction.md)|中等|待运行|无|
|T138|DeNovoSWE|makinacorpus/django-safedelete|[实现 Django 模型软删除策略与查询 API](../../tasks/batch300/denovo-makinacorpus_django-safedelete_pr243/instruction.md)|中等|待运行|无|
|T139|SWE-smith|instagram/monkeytype|[递归渲染泛型中嵌套的 Optional 和 None 注解](../../tasks/batch300/smith-instagram__monkeytype.70c3acf6.pr_172/instruction.md)|困难|待运行|无|
|T140|DeNovoSWE|geomet/geomet|[实现地理几何在 GeoJSON、WKT 和 WKB 等表示间的转换](../../tasks/batch300/denovo-geomet_geomet_pr103/instruction.md)|困难|待运行|无|
|T141|DeNovoSWE|realpython/codetiming|[实现 Python callable 和代码块计时 API](../../tasks/batch300/denovo-realpython_codetiming_pr50/instruction.md)|简单|待运行|无|
|T142|DeNovoSWE|facebookresearch/clusterscope|[实现 HPC 集群与节点资源形状的 API 和命令](../../tasks/batch300/denovo-facebookresearch_clusterscope_pr143/instruction.md)|困难|待运行|无|
|T143|SWE-smith|gruns/furl|[让 is_iterable_but_not_string 区分字符串和其他可迭代值](../../tasks/batch300/smith-gruns__furl.da386f68.func_basic__ofw6qkh3/instruction.md)|简单|待运行|无|
|T144|DeNovoSWE|serge-sans-paille/beniget|[实现 Python AST 定义与依赖链分析](../../tasks/batch300/denovo-serge-sans-paille_beniget_pr142/instruction.md)|困难|待运行|无|
|T145|SWE-smith|hips/autograd|[恢复自动微分对目标形状的广播](../../tasks/batch300/smith-hips__autograd.ac044f0d.lm_rewrite__bkyi80j0/instruction.md)|中等|待运行|无|
|T146|SWE-smith|pyparsing/pyparsing|[使 ParseBaseException 的字符串表示返回错误文本](../../tasks/batch300/smith-pyparsing__pyparsing.533adf47.combine_file__cej27pp2/instruction.md)|简单|待运行|无|
|T147|SWE-smith|scrapy/scrapy|[让 SpiderState 扩展还原保存的爬虫状态属性](../../tasks/batch300/smith-scrapy__scrapy.35212ec5.lm_rewrite__sdwcoseh/instruction.md)|简单|待运行|无|
|T148|DeNovoSWE|clemense/yourdfpy|[实现 URDF 描述载入、布局验证及模型序列化](../../tasks/batch300/denovo-clemense_yourdfpy_pr51/instruction.md)|困难|待运行|无|
|T149|SWE-smith|gruns/icecream|[修复无参数调用 IceCreamDebugger.configureOutput](../../tasks/batch300/smith-gruns__icecream.f76fef56.lm_rewrite__erunlraa/instruction.md)|简单|待运行|无|
|T150|DeNovoSWE|mrbin99/django-vite|[实现 Django 与 Vite 静态资产服务配置集成](../../tasks/batch300/denovo-mrbin99_django-vite_pr160/instruction.md)|中等|待运行|无|
|T151|SWE-smith|cool-rr/pysnooper|[恢复 PySnooper 跟踪生成器收到异常时的控制流](../../tasks/batch300/smith-cool-rr__pysnooper.57472b46.func_basic__yv7g4o9e/instruction.md)|中等|待运行|无|
|T152|DeNovoSWE|gorakhargosh/watchdog|[实现跨平台文件系统事件监控和分发](../../tasks/batch300/denovo-gorakhargosh_watchdog_pr1102/instruction.md)|困难|待运行|无|
|T153|SWE-smith|gruns/furl|[修复 Query.remove 删除单键时引用未初始化变量](../../tasks/batch300/smith-gruns__furl.da386f68.func_pm_ctrl_shuffle__3opgaxjl/instruction.md)|简单|待运行|无|
|T154|DeNovoSWE|niedakh/pqdm|[实现带进度条的并行映射工具](../../tasks/batch300/denovo-niedakh_pqdm_pr179/instruction.md)|中等|待运行|无|
|T155|DeNovoSWE|idlesign/vininfo|[实现车辆 VIN 字段解释与格式验证工具](../../tasks/batch300/denovo-idlesign_vininfo_pr30/instruction.md)|简单|待运行|无|
|T156|SWE-smith|scrapy/scrapy|[恢复导出器对字典、普通项目和嵌套字段的序列化](../../tasks/batch300/smith-scrapy__scrapy.35212ec5.combine_file__w9rinl5f/instruction.md)|中等|待运行|无|
|T157|SWE-smith|cool-rr/pysnooper|[支持单一类型与表示函数组成的自定义 repr 规则](../../tasks/batch300/smith-cool-rr__pysnooper.57472b46.lm_rewrite__xxcs25kj/instruction.md)|简单|待运行|无|
|T158|DeNovoSWE|python-poetry/cleo|[实现 Cleo 命令框架的解析、输入输出和交互工具](../../tasks/batch300/denovo-python-poetry_cleo_pr512/instruction.md)|困难|待运行|无|
|T159|DeNovoSWE|maximkulkin/lollipop|[实现 Python 对象模式、字段处理和转换框架](../../tasks/batch300/denovo-maximkulkin_lollipop_pr73/instruction.md)|困难|待运行|无|
|T160|DeNovoSWE|rasahq/rasa-sdk|[实现 Rasa 动作服务器 SDK 和执行约定](../../tasks/batch300/denovo-rasahq_rasa-sdk_pr105/instruction.md)|困难|待运行|无|
|T161|SWE-smith|facebookresearch/fvcore|[修复模型统计打印及 FLOP 文本和表格格式](../../tasks/batch300/smith-facebookresearch__fvcore.a491d5b9.combine_file__0e71vue2/instruction.md)|中等|待运行|无|
|T162|DeNovoSWE|masaccio/compact-json|[实现保留结构且控制换行的紧凑 JSON 格式器](../../tasks/batch300/denovo-masaccio_compact-json_pr30/instruction.md)|简单|待运行|无|
|T163|SWE-smith|scrapy/scrapy|[修复从 Scrapy response 初始化 Selector 的未定义变量](../../tasks/batch300/smith-scrapy__scrapy.35212ec5.func_pm_remove_assign__c7swzjwm/instruction.md)|中等|待运行|无|
|T164|DeNovoSWE|aio-libs/aioodbc|[实现 asyncio ODBC 连接、游标和连接池接口](../../tasks/batch300/denovo-aio-libs_aioodbc_pr289/instruction.md)|困难|待运行|无|
|T165|SWE-smith|facebookresearch/fvcore|[恢复 parameter_count 对模块层级的参数统计](../../tasks/batch300/smith-facebookresearch__fvcore.a491d5b9.lm_rewrite__pcccevul/instruction.md)|中等|待运行|无|
|T166|DeNovoSWE|singer-io/singer-python|[实现 Singer 数据同步协议库](../../tasks/batch300/denovo-singer-io_singer-python_pr183/instruction.md)|困难|待运行|无|
|T167|DeNovoSWE|josheppinette/python-logfmter|[实现 Python logging 的 logfmt 格式器](../../tasks/batch300/denovo-josheppinette_python-logfmter_pr55/instruction.md)|简单|待运行|无|
|T168|DeNovoSWE|jwodder/click-loglevel|[实现 Click 命令日志级别选项](../../tasks/batch300/denovo-jwodder_click-loglevel_pr17/instruction.md)|简单|待运行|无|
|T169|SWE-smith|facebookresearch/fvcore|[恢复卷积和线性层的 c2_msra_fill 初始化](../../tasks/batch300/smith-facebookresearch__fvcore.a491d5b9.lm_rewrite__hb5qu7fn/instruction.md)|简单|待运行|无|
|T170|SWE-smith|jsvine/pdfplumber|[修复词提取时 chars_share_line 的未初始化坐标](../../tasks/batch300/smith-jsvine__pdfplumber.02ff4313.func_pm_remove_assign__cl8sxf3o/instruction.md)|简单|待运行|无|
|T171|SWE-smith|facebookresearch/fvcore|[修复 JitModelAnalysis.disable_warnings 的反向语义](../../tasks/batch300/smith-facebookresearch__fvcore.a491d5b9.func_basic__a9ngsm4u/instruction.md)|简单|待运行|无|
|T172|SWE-smith|pyparsing/pyparsing|[修复 SkipTo 的匹配结果顺序和跳过边界](../../tasks/batch300/smith-pyparsing__pyparsing.533adf47.func_basic__az7126ma/instruction.md)|中等|待运行|无|
|T173|SWE-smith|jsvine/pdfplumber|[修复 PDF 页面对象读取时访问未初始化键](../../tasks/batch300/smith-jsvine__pdfplumber.02ff4313.func_pm_ctrl_shuffle__otk4qa8j/instruction.md)|简单|待运行|无|
|T174|SWE-smith|gruns/furl|[修正 furl.__ne__ 反映不同地址的比较](../../tasks/batch300/smith-gruns__furl.da386f68.func_basic__71sxm6ak/instruction.md)|简单|待运行|无|
|T175|DeNovoSWE|treasure-data/td-client-python|[实现 Treasure Data 的 Python 查询和表操作客户端](../../tasks/batch300/denovo-treasure-data_td-client-python_pr145/instruction.md)|困难|待运行|无|
|T176|SWE-smith|facebookresearch/fvcore|[校验 Transform.register_type 接收函数的签名](../../tasks/batch300/smith-facebookresearch__fvcore.a491d5b9.lm_rewrite__7t369tsx/instruction.md)|简单|待运行|无|
|T177|DeNovoSWE|matan1008/pykdebugparser|[实现 Darwin kdebug 跟踪文件的离线解析器及 CLI](../../tasks/batch300/denovo-matan1008_pykdebugparser_pr20/instruction.md)|困难|待运行|无|
|T178|SWE-smith|pyparsing/pyparsing|[修复 _UnboundedCache 对缓存键和值的保存](../../tasks/batch300/smith-pyparsing__pyparsing.533adf47.func_basic__b0k09noy/instruction.md)|简单|待运行|无|
|T179|SWE-smith|instagram/monkeytype|[让 list-modules 无结果时遵循正常的标准输出及错误约定](../../tasks/batch300/smith-instagram__monkeytype.70c3acf6.pr_106/instruction.md)|简单|待运行|无|
|T180|SWE-smith|cool-rr/pysnooper|[恢复跟踪器对自定义 repr 函数的分派](../../tasks/batch300/smith-cool-rr__pysnooper.57472b46.combine_file__271yh19z/instruction.md)|中等|待运行|无|
|T181|DeNovoSWE|tortoise/aerich|[实现 Tortoise ORM 的数据库迁移生成与应用工具](../../tasks/batch300/denovo-tortoise_aerich_pr7/instruction.md)|困难|待运行|无|
|T182|SWE-smith|scrapy/scrapy|[恢复 LxmlLinkExtractor 提取普通和受限 HTML 链接](../../tasks/batch300/smith-scrapy__scrapy.35212ec5.func_pm_ctrl_shuffle__bj0nw9w4/instruction.md)|中等|待运行|无|
|T183|SWE-smith|cknd/stackprinter|[修复 stackprinter 显示栈帧中变量值的格式](../../tasks/batch300/smith-cknd__stackprinter.219fcc52.combine_file__ari1pvlw/instruction.md)|中等|待运行|无|
|T184|SWE-smith|pyparsing/pyparsing|[修复 Unicode 可打印字符集合与空白排除](../../tasks/batch300/smith-pyparsing__pyparsing.533adf47.combine_file__w6db3qz4/instruction.md)|简单|待运行|无|
|T185|SWE-smith|hips/autograd|[修复 Autograd 对不同维度输入的形状扩充](../../tasks/batch300/smith-hips__autograd.ac044f0d.lm_rewrite__kx535eel/instruction.md)|中等|待运行|无|
|T186|DeNovoSWE|janusassetallocation/loman|[实现基于依赖计算图的 Python 工作流库](../../tasks/batch300/denovo-janusassetallocation_loman_pr86/instruction.md)|困难|待运行|无|
|T187|SWE-smith|facebookresearch/fvcore|[修复 to_float_tensor 的图像维度排列](../../tasks/batch300/smith-facebookresearch__fvcore.a491d5b9.func_basic__22og2iis/instruction.md)|中等|待运行|无|
|T188|SWE-smith|hips/autograd|[修复 Sylvester 方程求解的反向导数](../../tasks/batch300/smith-hips__autograd.ac044f0d.lm_rewrite__xavwbpqa/instruction.md)|困难|待运行|无|
|T189|SWE-smith|scrapy/scrapy|[恢复 MailSender 调试模式下回调接收的消息数据](../../tasks/batch300/smith-scrapy__scrapy.35212ec5.lm_rewrite__u614y6h5/instruction.md)|中等|待运行|无|
|T190|SWE-smith|cool-rr/pysnooper|[修复跟踪 Notebook 源文件名时未定义的匹配模式](../../tasks/batch300/smith-cool-rr__pysnooper.57472b46.pr_240/instruction.md)|简单|待运行|无|
|T191|DeNovoSWE|timofurrer/observable|[实现 Python 观察者的注册、移除和事件通知组件](../../tasks/batch300/denovo-timofurrer_observable_pr12/instruction.md)|简单|待运行|无|
|T192|DeNovoSWE|ultrabug/uhashring|[实现 Python 一致性哈希环和节点选择](../../tasks/batch300/denovo-ultrabug_uhashring_pr14/instruction.md)|中等|待运行|无|
|T193|SWE-smith|scrapy/scrapy|[修复 genspider 生成及 runspider 启动流程](../../tasks/batch300/smith-scrapy__scrapy.35212ec5.combine_module__v2ktsxkg/instruction.md)|困难|待运行|无|
|T194|SWE-smith|instagram/monkeytype|[修复 MonkeyType 配置路径省略括号时访问未定义 should_call](../../tasks/batch300/smith-instagram__monkeytype.70c3acf6.func_pm_remove_assign__yrpocwq5/instruction.md)|简单|待运行|无|
|T195|DeNovoSWE|nickstenning/honcho|[实现按 Procfile 并行管理多个子进程的 CLI](../../tasks/batch300/denovo-nickstenning_honcho_pr190/instruction.md)|中等|待运行|无|
|T196|DeNovoSWE|warpnet/salt-lint|[实现 Salt 配置文件的规则检查和 CLI 报告](../../tasks/batch300/denovo-warpnet_salt-lint_pr236/instruction.md)|中等|待运行|无|
|T197|DeNovoSWE|formencode/formencode|[实现表单数据的结构化校验、转换及错误处理](../../tasks/batch300/denovo-formencode_formencode_pr184/instruction.md)|困难|待运行|无|
|T198|SWE-smith|hips/autograd|[修复 gradient 在 axis=None 时的梯度处理](../../tasks/batch300/smith-hips__autograd.ac044f0d.lm_rewrite__2qr2vvm9/instruction.md)|中等|待运行|无|
|T199|DeNovoSWE|jakobgm/patito|[实现 Polars 表格验证及 Pydantic 模型约束](../../tasks/batch300/denovo-jakobgm_patito_pr121/instruction.md)|困难|待运行|无|
|T200|SWE-smith|instagram/monkeytype|[修复采样率为零时 CallTracer 的除零异常](../../tasks/batch300/smith-instagram__monkeytype.70c3acf6.func_pm_op_swap__g308uqre/instruction.md)|简单|待运行|无|
|T201|DeNovoSWE|awslabs/aws-embedded-metrics-python|[实现 CloudWatch Embedded Metrics 的日志事件输出](../../tasks/batch300/denovo-awslabs_aws-embedded-metrics-python_pr113/instruction.md)|中等|待运行|无|
|T202|SWE-smith|cknd/stackprinter|[修复 source_inspection 清理变量后引用未定义名称](../../tasks/batch300/smith-cknd__stackprinter.219fcc52.func_pm_remove_assign__p1ymybka/instruction.md)|简单|待运行|无|
|T203|DeNovoSWE|wolverdude/genson|[实现根据 JSON 样本生成模式的工具](../../tasks/batch300/denovo-wolverdude_genson_pr58/instruction.md)|中等|待运行|无|
|T204|DeNovoSWE|breuleux/ovld|[实现 Python 函数方法的类型驱动多重派发](../../tasks/batch300/denovo-breuleux_ovld_pr3/instruction.md)|困难|待运行|无|
|T205|SWE-smith|instagram/monkeytype|[恢复 is_forward_ref 引用，使存根能渲染前向注解](../../tasks/batch300/smith-instagram__monkeytype.70c3acf6.pr_127/instruction.md)|简单|待运行|无|
|T206|DeNovoSWE|scikit-hep/hepunits|[实现高能物理单位、前缀和换算常量接口](../../tasks/batch300/denovo-scikit-hep_hepunits_pr3/instruction.md)|简单|待运行|无|
|T207|SWE-smith|cknd/stackprinter|[修复 stackprinter.format 的 get_vars 未初始化 assignments](../../tasks/batch300/smith-cknd__stackprinter.219fcc52.func_pm_ctrl_shuffle__n3tlukn5/instruction.md)|简单|待运行|无|
|T208|DeNovoSWE|capitalone/datacompy|[实现多个 DataFrame 后端的数据比较与报告工具](../../tasks/batch300/denovo-capitalone_datacompy_pr450/instruction.md)|困难|待运行|无|
|T209|SWE-smith|facebookresearch/fvcore|[修复 matmul_flop_jit 对矩阵乘及广播形状的计算](../../tasks/batch300/smith-facebookresearch__fvcore.a491d5b9.func_pm_ctrl_shuffle__kd43vy4l/instruction.md)|简单|待运行|无|
|T210|DeNovoSWE|bambinos/formulae|[实现统计公式表达式解析及模型/设计矩阵生成](../../tasks/batch300/denovo-bambinos_formulae_pr115/instruction.md)|困难|待运行|无|
|T211|SWE-smith|gruns/icecream|[修复 Source 取得带缩进的源代码时访问错误属性](../../tasks/batch300/smith-gruns__icecream.f76fef56.lm_rewrite__wqro9g2d/instruction.md)|简单|待运行|无|
|T212|DeNovoSWE|grokzen/pykwalify|[实现 YAML/JSON 的规则驱动结构校验器](../../tasks/batch300/denovo-grokzen_pykwalify_pr188/instruction.md)|困难|待运行|无|
|T213|DeNovoSWE|feldroy/air|[实现 Python 的轻量 Web 及 HTML 组件框架](../../tasks/batch300/denovo-feldroy_air_pr273/instruction.md)|中等|待运行|无|
|T214|SWE-smith|gruns/furl|[修复布尔 query_dont_quote 对 URL 查询编码的控制](../../tasks/batch300/smith-gruns__furl.da386f68.func_pm_ctrl_invert_if__dwkux7wb/instruction.md)|简单|待运行|无|
|T215|SWE-smith|instagram/monkeytype|[记录函数调用中的仅限关键字参数](../../tasks/batch300/smith-instagram__monkeytype.70c3acf6.pr_304/instruction.md)|简单|待运行|无|
|T216|SWE-smith|cool-rr/pysnooper|[恢复 Tracer 收集调用和变量变化事件](../../tasks/batch300/smith-cool-rr__pysnooper.57472b46.lm_rewrite__mbpu9f4n/instruction.md)|中等|待运行|无|
|T217|SWE-smith|gruns/furl|[修复 Path.normalize 的路径段归一化](../../tasks/batch300/smith-gruns__furl.da386f68.func_basic__jvkgvrku/instruction.md)|简单|待运行|无|
|T218|DeNovoSWE|mtkennerly/dunamai|[实现从版本控制状态计算动态版本的工具](../../tasks/batch300/denovo-mtkennerly_dunamai_pr54/instruction.md)|中等|待运行|无|
|T219|SWE-smith|hips/autograd|[修复 JVPNode 和 VJPNode 的构造参数](../../tasks/batch300/smith-hips__autograd.ac044f0d.lm_rewrite__q4i5w13g/instruction.md)|中等|待运行|无|
|T220|SWE-smith|gruns/icecream|[让 ic 对单参数返回原值，对多个参数返回元组](../../tasks/batch300/smith-gruns__icecream.f76fef56.func_pm_ctrl_invert_if__7iujb6a9/instruction.md)|简单|待运行|无|
|T221|DeNovoSWE|thesimj/envyaml|[实现可展开环境变量的 YAML 配置读取器](../../tasks/batch300/denovo-thesimj_envyaml_pr36/instruction.md)|简单|待运行|无|
|T222|SWE-smith|scrapy/scrapy|[恢复 startproject 对目标目录和模板的处理](../../tasks/batch300/smith-scrapy__scrapy.35212ec5.combine_file__vrp5gh0x/instruction.md)|中等|待运行|无|
|T223|SWE-smith|gruns/icecream|[让 configureOutput 应用传入的调试输出配置](../../tasks/batch300/smith-gruns__icecream.f76fef56.func_pm_remove_assign__0qxyj4dh/instruction.md)|中等|待运行|无|
|T224|SWE-smith|jsvine/pdfplumber|[恢复 PDF 曲线按顶点转换为表格边线](../../tasks/batch300/smith-jsvine__pdfplumber.02ff4313.lm_rewrite__dbfvmo3i/instruction.md)|中等|待运行|无|
|T225|SWE-smith|jsvine/pdfplumber|[修复 WordExtractor 的旋转字符方向参数](../../tasks/batch300/smith-jsvine__pdfplumber.02ff4313.func_pm_op_swap__gz6m4u6a/instruction.md)|简单|待运行|无|
|T226|SWE-smith|jsvine/pdfplumber|[恢复 filter_edges 对方向参数的校验](../../tasks/batch300/smith-jsvine__pdfplumber.02ff4313.func_pm_remove_cond__04bap4sh/instruction.md)|简单|待运行|无|
|T227|DeNovoSWE|virtuslab/git-machete|[实现以依赖树表示堆叠 Git 分支的管理工具](../../tasks/batch300/denovo-virtuslab_git-machete_pr839/instruction.md)|困难|待运行|无|
|T228|SWE-smith|cknd/stackprinter|[修复 head_e 指定时源码注解的头部行数](../../tasks/batch300/smith-cknd__stackprinter.219fcc52.func_pm_op_break_chains__zw6byg6p/instruction.md)|简单|待运行|无|
|T229|DeNovoSWE|gmr/pamqp|[实现 AMQP 数据类型和帧的 Python 编解码](../../tasks/batch300/denovo-gmr_pamqp_pr52/instruction.md)|困难|待运行|无|
|T230|SWE-smith|jsvine/pdfplumber|[修复 PDF 结构树 find_all 对正则的匹配](../../tasks/batch300/smith-jsvine__pdfplumber.02ff4313.func_pm_ctrl_invert_if__2sl4zapi/instruction.md)|简单|待运行|无|
|T231|SWE-smith|hips/autograd|[恢复 scipy.signal 卷积及其梯度行为](../../tasks/batch300/smith-hips__autograd.ac044f0d.lm_rewrite__pdkg065d/instruction.md)|困难|待运行|无|
|T232|SWE-smith|cknd/stackprinter|[让 trim_source 返回格式化所需的有序源码片段](../../tasks/batch300/smith-cknd__stackprinter.219fcc52.combine_file__jydt6akr/instruction.md)|中等|待运行|无|
|T233|SWE-smith|scrapy/scrapy|[让 ResponseTypes.from_args 按 URL 推断响应类型](../../tasks/batch300/smith-scrapy__scrapy.35212ec5.func_pm_remove_cond__pjogstll/instruction.md)|简单|待运行|无|
|T234|SWE-smith|cknd/stackprinter|[让纯文本异常格式化避免访问颜色方案专属属性](../../tasks/batch300/smith-cknd__stackprinter.219fcc52.func_pm_ctrl_invert_if__i0y1rkni/instruction.md)|简单|待运行|无|
|T235|SWE-smith|jsvine/pdfplumber|[修复表格查找阶段的字符串运算类型错误](../../tasks/batch300/smith-jsvine__pdfplumber.02ff4313.func_pm_op_change__oz0byeuv/instruction.md)|简单|待运行|无|
|T236|SWE-smith|pyparsing/pyparsing|[恢复 pyparsing 测试辅助工具的断言和结果检查](../../tasks/batch300/smith-pyparsing__pyparsing.533adf47.combine_file__dsi7jva0/instruction.md)|中等|待运行|无|
|T237|DeNovoSWE|contentful/contentful-management.py|[实现 Contentful 内容管理 SDK 的 API 和对象资源生命周期](../../tasks/batch300/denovo-contentful_contentful-management.py_pr119/instruction.md)|困难|待运行|无|
|T238|SWE-smith|hips/autograd|[修复 Box 构造时的参数不匹配](../../tasks/batch300/smith-hips__autograd.ac044f0d.lm_rewrite__rvw481ak/instruction.md)|中等|待运行|无|
|T239|DeNovoSWE|reportportal/agent-python-robotframework|[实现 Robot Framework 测试结果到 ReportPortal 的监听器](../../tasks/batch300/denovo-reportportal_agent-python-robotframework_pr120/instruction.md)|中等|待运行|无|
|T240|SWE-smith|gruns/furl|[修复 Fragment 只含路径或查询时的真假判断](../../tasks/batch300/smith-gruns__furl.da386f68.func_basic__zmv8p84h/instruction.md)|简单|待运行|无|
|T241|SWE-smith|hips/autograd|[修复 eigh 对特征值和特征向量的梯度计算](../../tasks/batch300/smith-hips__autograd.ac044f0d.lm_rewrite__itqin8qh/instruction.md)|困难|待运行|无|
|T242|SWE-smith|pyparsing/pyparsing|[修复 Located 表达式的起止位置和结果形状](../../tasks/batch300/smith-pyparsing__pyparsing.533adf47.func_basic__9fc57jao/instruction.md)|中等|待运行|无|
|T243|SWE-smith|gruns/icecream|[统一 IceCreamDebugger._formatArgs 的参数展示行为](../../tasks/batch300/smith-gruns__icecream.f76fef56.lm_rewrite__qcka30da/instruction.md)|中等|待运行|无|
|T244|DeNovoSWE|asottile/tokenize-rt|[实现 Python token 的无损转换与定位工具](../../tasks/batch300/denovo-asottile_tokenize-rt_pr155/instruction.md)|中等|待运行|无|
|T245|DeNovoSWE|goodmami/wn|[实现从 WordNet 格式加载并查询词汇关系的工具](../../tasks/batch300/denovo-goodmami_wn_pr288/instruction.md)|困难|待运行|无|
|T246|DeNovoSWE|syrusakbary/promise|[实现 Promises/A+ 风格的异步计算与组合](../../tasks/batch300/denovo-syrusakbary_promise_pr76/instruction.md)|困难|待运行|无|
|T247|SWE-smith|cknd/stackprinter|[修复属性访问中变量名的词元边界](../../tasks/batch300/smith-cknd__stackprinter.219fcc52.func_pm_op_change__r4mb61ew/instruction.md)|简单|待运行|无|
|T248|DeNovoSWE|pre-commit/pre-commit-hooks|[实现多个可独立运行的 Git pre-commit 检查程序](../../tasks/batch300/denovo-pre-commit_pre-commit-hooks_pr1202/instruction.md)|困难|待运行|无|
|T249|SWE-smith|scrapy/scrapy|[恢复 Scrapy shell 调用 fetch 时的异步响应](../../tasks/batch300/smith-scrapy__scrapy.35212ec5.pr_5760/instruction.md)|中等|待运行|无|
|T250|SWE-smith|hips/autograd|[修复排序在多维数组上的轴处理](../../tasks/batch300/smith-hips__autograd.ac044f0d.lm_rewrite__62xrpn0x/instruction.md)|中等|待运行|无|
|T251|SWE-smith|scrapy/scrapy|[恢复 Scheduler 的队列入列方法](../../tasks/batch300/smith-scrapy__scrapy.35212ec5.func_pm_class_rm_funcs__ljdcisko/instruction.md)|中等|待运行|无|
|T252|SWE-smith|pyparsing/pyparsing|[修复 ParseException 构造参数的顺序和错误定位](../../tasks/batch300/smith-pyparsing__pyparsing.533adf47.combine_file__b756s2rd/instruction.md)|简单|待运行|无|
|T253|DeNovoSWE|cbornet/blockbuster|[实现 asyncio 阻塞调用检测辅助工具](../../tasks/batch300/denovo-cbornet_blockbuster_pr39/instruction.md)|中等|待运行|无|
|T254|SWE-smith|pyparsing/pyparsing|[修复 And._ErrorStop 构造时的 TypeError](../../tasks/batch300/smith-pyparsing__pyparsing.533adf47.func_basic__9bbztdlc/instruction.md)|简单|待运行|无|
|T255|DeNovoSWE|pyapp-kit/pyconify|[实现 Iconify 图标的请求与渲染辅助库](../../tasks/batch300/denovo-pyapp-kit_pyconify_pr31/instruction.md)|中等|待运行|无|
|T256|DeNovoSWE|sceptre/sceptre-file-resolver|[实现 Sceptre 本地文件解析器扩展](../../tasks/batch300/denovo-sceptre_sceptre-file-resolver_pr5/instruction.md)|简单|待运行|无|
|T257|DeNovoSWE|tolomea/django-auto-prefetch|[实现 Django ORM 自动预取的模型和查询扩展](../../tasks/batch300/denovo-tolomea_django-auto-prefetch_pr3/instruction.md)|中等|待运行|无|
|T258|DeNovoSWE|reagento/adaptix|[实现 dataclass_factory 的类型驱动对象装载、转储与转换框架](../../tasks/batch300/denovo-reagento_adaptix_pr8/instruction.md)|困难|待运行|无|
|T259|SWE-smith|gruns/icecream|[修复 ic 对多行文本和长参数列表的换行和缩进](../../tasks/batch300/smith-gruns__icecream.f76fef56.lm_rewrite__8crq4shx/instruction.md)|中等|待运行|无|
|T260|DeNovoSWE|googleapis/proto-plus-python|[实现 Python 类对 protobuf 消息的高层包装](../../tasks/batch300/denovo-googleapis_proto-plus-python_pr519/instruction.md)|困难|待运行|无|
|T261|DeNovoSWE|bczsalba/pytermgui|[实现文本终端 UI 的布局、窗口和组件框架](../../tasks/batch300/denovo-bczsalba_pytermgui_pr122/instruction.md)|困难|待运行|无|
|T262|SWE-smith|jsvine/pdfplumber|[修复 cluster_list 按容差对 PDF 坐标聚类](../../tasks/batch300/smith-jsvine__pdfplumber.02ff4313.func_pm_ctrl_invert_if__ngsgk4s9/instruction.md)|中等|待运行|无|
|T263|SWE-smith|gruns/icecream|[恢复 ic 输出的文件、位置及调用上下文](../../tasks/batch300/smith-gruns__icecream.f76fef56.lm_rewrite__t4ny5zfz/instruction.md)|中等|待运行|无|
|T264|SWE-smith|facebookresearch/fvcore|[恢复 CfgNode 与基类的配置合并和属性契约](../../tasks/batch300/smith-facebookresearch__fvcore.a491d5b9.func_pm_class_rm_base__zq9xtdri/instruction.md)|中等|待运行|无|
|T265|DeNovoSWE|sarugaku/plette|[实现 Pipfile 和锁文件的 Python 数据模型](../../tasks/batch300/denovo-sarugaku_plette_pr57/instruction.md)|中等|待运行|无|
|T266|SWE-smith|pyparsing/pyparsing|[使日期转换解析动作在失败时抛出 ParseException](../../tasks/batch300/smith-pyparsing__pyparsing.533adf47.func_basic__a2bscwf4/instruction.md)|简单|待运行|无|
|T267|DeNovoSWE|connorferster/handcalcs|[实现将 Python 数学计算渲染成 LaTeX 的工具](../../tasks/batch300/denovo-connorferster_handcalcs_pr210/instruction.md)|困难|待运行|无|
|T268|SWE-smith|jsvine/pdfplumber|[修复旋转 PDF 页面读取批注时的未初始化变量](../../tasks/batch300/smith-jsvine__pdfplumber.02ff4313.func_pm_ctrl_shuffle__ndkceq3f/instruction.md)|简单|待运行|无|
|T269|SWE-smith|gruns/furl|[让 Query.params 返回预期的参数集合类型](../../tasks/batch300/smith-gruns__furl.da386f68.func_basic__ng6rzcst/instruction.md)|中等|待运行|无|
|T270|SWE-smith|instagram/monkeytype|[使 MonkeyType 正确渲染 future annotations 的字符串注解](../../tasks/batch300/smith-instagram__monkeytype.70c3acf6.pr_148/instruction.md)|中等|待运行|无|
|T271|DeNovoSWE|wwrechard/pydlm|[实现动态线性模型的拟合与预测工具](../../tasks/batch300/denovo-wwrechard_pydlm_pr82/instruction.md)|困难|待运行|无|
|T272|SWE-smith|scrapy/scrapy|[按配置正确安装 Twisted reactor，并保留默认路径](../../tasks/batch300/smith-scrapy__scrapy.35212ec5.func_pm_ctrl_invert_if__g163t06r/instruction.md)|中等|待运行|无|
|T273|SWE-smith|cool-rr/pysnooper|[支持自定义 repr 的条件和处理器配对](../../tasks/batch300/smith-cool-rr__pysnooper.57472b46.lm_rewrite__g0pq8oow/instruction.md)|中等|待运行|无|
|T274|DeNovoSWE|robotools/fontmath|[实现 UFO 字体源的插值、缩放及差分工具](../../tasks/batch300/denovo-robotools_fontmath_pr177/instruction.md)|困难|待运行|无|
|T275|DeNovoSWE|zalmane/copybook|[实现 COBOL copybook 字段及记录布局解析](../../tasks/batch300/denovo-zalmane_copybook_pr19/instruction.md)|中等|待运行|无|
|T276|SWE-smith|pyparsing/pyparsing|[让 OnlyOnce.reset 清除一次性解析动作状态](../../tasks/batch300/smith-pyparsing__pyparsing.533adf47.combine_file__qjk539ms/instruction.md)|简单|待运行|无|
|T277|SWE-smith|jsvine/pdfplumber|[修复 PDF 词边界判定中的字符间距容差](../../tasks/batch300/smith-jsvine__pdfplumber.02ff4313.func_pm_ctrl_invert_if__w7c4tpz4/instruction.md)|中等|待运行|无|
|T278|SWE-smith|cknd/stackprinter|[保留栈帧格式中的空字符串和有意义的空格](../../tasks/batch300/smith-cknd__stackprinter.219fcc52.combine_file__eusfx4hz/instruction.md)|简单|待运行|无|
|T279|SWE-smith|hips/autograd|[修复 make_vjp 返回值解包与反向导数结果](../../tasks/batch300/smith-hips__autograd.ac044f0d.lm_rewrite__x43lsuap/instruction.md)|中等|待运行|无|
|T280|DeNovoSWE|evergreen-ci/evergreen.py|[实现 Evergreen 持续集成的 Python API 客户端和命令工具](../../tasks/batch300/denovo-evergreen-ci_evergreen.py_pr138/instruction.md)|困难|待运行|无|
|T281|DeNovoSWE|ofek/msgspec-click|[实现 msgspec 数据结构到 Click 参数的集成](../../tasks/batch300/denovo-ofek_msgspec-click_pr3/instruction.md)|中等|待运行|无|
|T282|DeNovoSWE|python-lsp/pylsp-mypy|[实现 Python LSP 与 mypy 的诊断适配插件](../../tasks/batch300/denovo-python-lsp_pylsp-mypy_pr108/instruction.md)|中等|待运行|无|
|T283|SWE-smith|gruns/furl|[让 callable_attr 对不存在的属性返回 False](../../tasks/batch300/smith-gruns__furl.da386f68.func_basic__3r8o0mph/instruction.md)|简单|待运行|无|
|T284|SWE-smith|pyparsing/pyparsing|[修复 condition_as_parse_action 的参数顺序及返回类型](../../tasks/batch300/smith-pyparsing__pyparsing.533adf47.func_basic__2bzkfgau/instruction.md)|中等|待运行|无|
|T285|SWE-smith|gruns/furl|[修复 URL 片段在存在等号时区分查询和路径](../../tasks/batch300/smith-gruns__furl.da386f68.func_basic__affh6me1/instruction.md)|中等|待运行|无|
|T286|DeNovoSWE|aws-samples/amazon-textract-response-parser|[实现 Textract JSON 输出的文档对象与查询层](../../tasks/batch300/denovo-aws-samples_amazon-textract-response-parser_pr181/instruction.md)|困难|待运行|无|
|T287|SWE-smith|jsvine/pdfplumber|[恢复 PDF 文档元数据提取](../../tasks/batch300/smith-jsvine__pdfplumber.02ff4313.lm_rewrite__yr6s42or/instruction.md)|中等|待运行|无|
|T288|SWE-smith|cknd/stackprinter|[修复 get_info 处理 frame 对象时的未初始化变量](../../tasks/batch300/smith-cknd__stackprinter.219fcc52.func_pm_remove_cond__tbtz9a36/instruction.md)|简单|待运行|无|
|T289|SWE-smith|scrapy/scrapy|[恢复 Scrapy 合约钩子传播 KeyboardInterrupt 等异常](../../tasks/batch300/smith-scrapy__scrapy.35212ec5.pr_6542/instruction.md)|中等|待运行|无|
|T290|DeNovoSWE|mivek/python-metar-taf-parser|[实现 METAR/TAF 航空天气文本解码和数据模型](../../tasks/batch300/denovo-mivek_python-metar-taf-parser_pr73/instruction.md)|中等|待运行|无|
|T291|SWE-smith|pyparsing/pyparsing|[修复 ParseResults 按名称和按下标访问的结果](../../tasks/batch300/smith-pyparsing__pyparsing.533adf47.func_basic__5issabxs/instruction.md)|中等|待运行|无|
|T292|DeNovoSWE|Kludex/mangum|[实现 AWS Lambda 事件与 ASGI 请求响应之间的适配](../../tasks/batch300/denovo-kludex_mangum_pr280/instruction.md)|困难|待运行|无|
|T293|SWE-smith|instagram/monkeytype|[恢复 Python 3.9 下对类型限定名称的支持](../../tasks/batch300/smith-instagram__monkeytype.70c3acf6.pr_217/instruction.md)|中等|待运行|无|
|T294|DeNovoSWE|fohrloop/wakepy|[实现跨平台保持 CPU 或屏幕唤醒的 Python 上下文 API](../../tasks/batch300/denovo-fohrloop_wakepy_pr479/instruction.md)|中等|待运行|无|
|T295|SWE-smith|instagram/monkeytype|[修复函数存根签名的行长边界计算](../../tasks/batch300/smith-instagram__monkeytype.70c3acf6.func_pm_op_change_const__zg2496rz/instruction.md)|简单|待运行|无|
|T296|SWE-smith|jsvine/pdfplumber|[修复 dedupe_chars 的字符去重匹配](../../tasks/batch300/smith-jsvine__pdfplumber.02ff4313.lm_rewrite__ufb03gh2/instruction.md)|中等|待运行|无|
|T297|SWE-smith|instagram/monkeytype|[修复渲染 classmethod 存根时的字符串类型错误](../../tasks/batch300/smith-instagram__monkeytype.70c3acf6.func_pm_op_change__hi4uofav/instruction.md)|简单|待运行|无|
|T298|DeNovoSWE|kpfleming/jinjanator-plugins|[实现 Jinjanator 构建插件的接口与加载约定](../../tasks/batch300/denovo-kpfleming_jinjanator-plugins_pr29/instruction.md)|中等|待运行|无|
|T299|DeNovoSWE|dhatim/python-license-check|[实现 Python 项目许可证元数据检查命令](../../tasks/batch300/denovo-dhatim_python-license-check_pr125/instruction.md)|简单|待运行|无|
|T300|SWE-smith|facebookresearch/fvcore|[让 smooth_l1_loss 支持空张量](../../tasks/batch300/smith-facebookresearch__fvcore.a491d5b9.lm_rewrite__xf1uoaqp/instruction.md)|简单|待运行|无|
