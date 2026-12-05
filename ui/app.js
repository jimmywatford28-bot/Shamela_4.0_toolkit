/* Shamela editor — interface logic (vanilla JS, no network dependencies) */
'use strict';

/* ------------------------------------------------------------------ i18n */
const I18N = {
  ar: {
    nav_library: 'المكتبة', pane_cats: 'أقسام الكتب', pane_books: 'كتب القسم',
    rail_note: 'أغلق الشاملة قبل الحفظ', all_books: 'كل الكتب',
    cat_search: 'بحث في الأقسام…', global_ph: 'ابحث في كل الكتب… (Enter)',
    books_search: 'بحث في هذا القسم — الاسم أو المؤلف أو الرقم',
    book_open: 'فتح', theme_dark: 'الوضع الليلي', theme_light: 'الوضع الفاتح',
    index_ready: 'الفهرس متاح', index_off_chip: 'الفهرس متوقف',
    tab_categories: 'الأقسام', tab_books: 'الكتب', tab_authors: 'المؤلفون',
    tab_order: 'الترتيب', tab_integrity: 'الفحص', tab_backups: 'النسخ الاحتياطي',
    connect_title: 'اختر مجلد الشاملة', connect_go: 'اتصال',
    connect_hint: 'المجلد الذي يحتوي على <code>database/master.db</code>. اترك البرنامج مغلقًا أثناء التعديل.',
    cat_title: 'الأقسام وترتيبها',
    cat_hint: 'اسحب الأقسام أو استخدم الأسهم لتغيير ترتيبها، ثم اضغط «حفظ الترتيب». البرنامج يقرأ ترتيب الأقسام من العمود category_order.',
    cat_add: 'إضافة قسم', cat_save: 'حفظ الترتيب', cat_alpha: 'ترتيب أبجدي',
    books_title: 'الكتب',
    books_hint: 'اختر الكتب ثم طبّق عملية جماعية، أو اضغط على كتاب لتعديل بياناته.',
    search: 'بحث',
    auth_title: 'المؤلفون',
    auth_hint: 'عدّل الاسم أو سنة الوفاة. تغيير اسم المؤلف يُحدّث اسمه في كل كتبه. الدمج يزيل التكرار.',
    order_title: 'ترتيب الكتب داخل القسم',
    order_warn: 'البرنامج يرتّب كتب القسم تلقائيًا: سنة النشر ثم اسم المؤلف ثم اسم الكتاب. لفرض ترتيبك يكتب المحرر أرقام الترتيب في حقل سنة النشر فتظهر «تاريخ النشر بالشاملة: 1، 2، 3…» بدل السنة. السنة الحقيقية محفوظة، وزر «إرجاع التواريخ» يعيدها.',
    int_title: 'فحص المكتبة',
    int_hint: 'مشاكل تمنع ظهور بعض الكتب أو تسبب تكرارًا. اضغط على العدد لعرض الكتب.',
    bak_title: 'النسخ الاحتياطي والتراجع',
    bak_hint: 'قبل كل تعديل يأخذ المحرر نسخة كاملة من master.db. استعادة نسخة تُرجع المكتبة كما كانت.',
    /* dynamic */
    app_title: 'محرر الشاملة', books: 'كتاب', categories: 'قسم', authors: 'مؤلف',
    not_connected: 'غير متصل', rename: 'تغيير الاسم', del: 'حذف', merge: 'دمج في…',
    up: 'أعلى', down: 'أسفل', order_badge: 'ترتيب مفروض',
    save: 'حفظ', cancel: 'إلغاء', close: 'إغلاق', edit: 'تعديل',
    saved: 'تم الحفظ', failed: 'فشل', no_rows: 'لا نتائج',
    empty_cat: 'لا كتب في هذا القسم', all_cats: '— كل الأقسام —',
    confirm_del_cat: 'حذف القسم «{n}»؟',
    confirm_del_cat_books: 'القسم «{n}» فيه {c} كتابًا. اختر قسمًا لنقلها إليه (أو ألغِ).',
    confirm_merge_cat: 'دمج القسم «{a}» في «{b}»؟ تنتقل كل كتبه.',
    confirm_apply_order: 'تطبيق ترتيبك على قسم «{n}»؟ ستُكتب سنة النشر 1…{c} لهذه الكتب، والاسم الحقيقي للسنة محفوظ.',
    confirm_restore: 'إرجاع التواريخ الحقيقية لكل كتب هذا القسم؟',
    confirm_del_author: 'حذف المؤلف «{n}»؟',
    confirm_merge_author: 'دمج «{a}» في «{b}»؟ تنتقل كتبه كلها إلى «{b}».',
    confirm_restore_backup: 'استعادة النسخة {n}؟ تُستبدل المكتبة الحالية بالكامل (وتُؤخذ نسخة من الحالة الحالية أولًا).',
    confirm_save_book: 'حفظ تعديلات الكتاب {n}؟',
    forced: 'مفروض', not_forced: 'ترتيب طبيعي',
    applied: 'طُبِّق الترتيب ({c} كتابًا)', restored: 'أُرجعت التواريخ ({c})',
    name: 'الاسم', author: 'المؤلف', category: 'القسم', date: 'سنة النشر',
    true_date: 'السنة الحقيقية', hidden: 'مخفي', printed: 'مطبوع',
    meta: 'بيانات إضافية (meta_data)', pages: 'الصفحات', titles: 'التراجم',
    file: 'ملف البنية', yes: 'نعم', no: 'لا', missing: 'غير موجود',
    betaka: 'بطاقة الكتاب', betaka_need_java: 'تحرير البطاقة يحتاج جافا (لم يُعثر عليه).',
    betaka_note: 'البطاقة محفوظة في فهرس البحث، وتُكتب هناك مباشرة.',
    pick_author: 'ابحث عن المؤلف', create_author: 'إنشاء مؤلف', new_cat: 'أو قسم جديد بالاسم',
    death_hint: '1443 · بعد 272 · ق 4 · معاصر', forced_cats: 'أقسام بترتيب مفروض',
    th_id: '#', th_book_name: 'اسم الكتاب', th_author: 'المؤلف', th_category: 'القسم',
    th_year: 'السنة', th_name: 'الاسم', th_death_text: 'الوفاة (نص)', th_death_num: 'الرقم',
    th_books: 'الكتب',
    opt_hidden_no: 'غير المخفية', opt_hidden_all: 'الكل', opt_hidden_only: 'المخفية فقط',
    opt_text_all: 'كل الكتب', opt_text_in: 'في المكتبة فقط', opt_text_out: 'غير الموجودة فقط',
    text_chip: 'في المكتبة', text_missing: 'بلا نص', no_text: 'بلا نص',
    text_flag_note: 'مجلد الكتب غير موجود — الحالة مأخوذة من إشارة الدليل (major_ondisk)',
    opt_order_id: 'رقم الكتاب', opt_order_name: 'الاسم', opt_order_date: 'التاريخ', opt_order_author: 'المؤلف',
    prev: '‹ السابق', next: 'التالي ›',
    bulk_move: 'نقل', bulk_assign: 'تعيين', bulk_hide: 'إخفاء', bulk_show: 'إظهار',
    bulk_append: 'إلحاق بآخر القسم', bulk_index: 'تحديث الفهرسة', bulk_delete: 'حذف',
    bulk_clear: 'إلغاء التحديد', save_changes: 'حفظ التعديلات',
    tab_old: 'القديمة',
    tab_transfer: 'النقل',
    tr_title: 'نقل كتب من مكتبة شاملة أخرى (v4) إلى هذه المكتبة',
    tr_hint: 'أشِر المحرر إلى مجلد مكتبة أخرى (المجلد الذي فيه database/master.db). يقرأ المحرر فهرسها ونصوصها ولا يكتب فيها شيئًا، ولا تحتاج إلى إغلاق تلك المكتبة. ثم يعرض: ما ليس عندك (سيُنقل)، وما هو عندك بنصه أو نُقل سابقًا (مكرر، يُتجاهل)، وما لا نص له في المصدر. وما تؤشّره يُكتب هنا سريعًا: بقسمٍ ومؤلفٍ يُطابَقان بالاسم (ويُنشآن إن لم يكونا)، ونصًّا كاملًا وبطاقة وملف بنية. أغلق هذه المكتبة (الشاملة) قبل النقل، فالنقل يكتب في فهرسها.',
    tr_path_ph: 'مثال:  D:\\Shamela2   أو   ~/shamela-other',
    tr_scan: 'افحص المكتبة',
    tr_chip_from: 'في المصدر', tr_chip_text: 'لها نص في المصدر', tr_chip_new: 'سيُنقل',
    tr_chip_dupe: 'مكرر — عندك بنصه', tr_chip_notext: 'بلا نص في المصدر',
    tr_chip_in_a: 'كتب هذه المكتبة',
    tr_tab_new: 'سيُنقل ({n})',
    tr_tab_notext: 'بلا نص ({n})',
    tr_k_new: 'سيُنقل', tr_k_dupe: 'مكرر — عندك بنصه', tr_k_edition: 'طبعة أخرى عندك',
    tr_k_state: 'نُقل في مرة سابقة',
    tr_k_notext: 'لا نص له في المصدر — لا يُنقل',
    tr_pol_force: 'المكرر الموجود في مكتبتك: أضفه للتحديد (نسخة ثانية)',
    tr_pol_edit: 'الطبعات الأخرى: أضفها للتحديد',
    tr_pol_state: 'ما نُقل في مرة سابقة: أضفه للتحديد',
    tr_cat_sort_source: 'ترتيب المكتبة المصدر',
    tr_keep_hidden: 'احفظ علامة الإخفاء كما في المصدر',
    tr_category: 'القسم في هذه المكتبة', tr_cat_source: 'كما في المصدر',
    tr_run: 'انقل المحدد إلى هذه المكتبة', tr_done: 'انتهى: نُقل {w}، تُرك {s}، فشل {f}.',
    tr_progress: 'نُقل {w} · تُرك {s} · فشل {f} — {d} من {t}', tr_empty: 'لا كتب في هذه المجموعة.',
    tr_nothing_new: 'كل كتب هذه المكتبة موجودة عندك أو بلا نص — لا جديد يُنقل.',
    old_title: 'مكتبة الشاملة القديمة — استيراد كاملة أو ما تختاره',
    old_hint: 'اكتب مسار مجلد الشاملة القديمة (المجلد الذي فيه Books و Files/main.mdb، أو مجلده Files أو Books). يقرأ المحرر فهرسه ولا يكتب فيه شيئًا، ثم يعرض ثلاث مجموعات: ما سيُضاف، وما سيُتجاهل لأنه في مكتبتك أو استُورد قبلًا، وما لا نص له على هذا الجهاز. اختر ما تريد ثم «ابدأ الاستيراد» — يعمل برنامج الاستيراد (bok2shamela.py oldimport) في الخلفية، وأرقام شريط التقدّم من الاستيراد نفسه لا تقديرًا من الواجهة.',
    old_path_ph: 'مثال:  C:\\Users\\HP\\Downloads\\Shamela   أو   ~/shamela3',
    old_scan: 'افحص المجلد', old_scan_working: 'يقرأ الفهرس…',
    old_scan_progress: 'قرأ {d} من {t} بطاقة…',
    old_nothing_new: 'كل كتب هذا المجلد إما موجودة عندك أو لا نص لها — لا جديد يُضاف.',
    old_pol_force: 'المكرر الموجود في مكتبتك: أضفه للتحديد (نسخة ثانية)',
    old_pol_edit: 'الطبعات الأخرى: أضفها للتحديد',
    old_pol_state: 'ما استُورد في مرة سابقة: أضفه للتحديد',
    old_pol_orphans: 'أضف الكتب بلا بطاقة في الفهرس',
    old_tab_new: 'سيُضاف ({n})', old_tab_dupe: 'مكرر ({n})', old_tab_missing: 'بلا نص ({n})',
    old_search_ph: 'بحث في العناوين…',
    old_sel_all: 'الكل', old_sel_none: 'لا شيء',
    old_rescan: 'إعادة الفحص',
    old_cached_at: 'من الفهرس المحفوظ — آخر فحص: {when}',
    old_cache_hit: 'هذه المكتبة مفحوصة من قبل — عرضتُ الفهرس المحفوظ في لحظة. «إعادة الفحص» يقرؤها من جديد.',
    old_cats_title: 'أقسام المكتبة القديمة',
    old_cat_search: 'بحث في الأقسام…',
    old_cats_all: 'كل الأقسام',
    old_cat_note: 'اختر قسمًا لتعرض كتبه وحدها؛ ومربّع الاختيار بجانبه يؤشّر كل كتبه.',
    old_cat_pick: 'أشّر كل كتب هذا القسم التي يمكن استيرادها',
    old_filtering: 'القسم: {name}',
    old_filter_off: 'كل الأقسام',
    old_cat_none: 'بلا قسم',
    old_cat_sort: 'ترتيب الأقسام',
    old_cat_sort_source: 'ترتيب المكتبة القديمة',
    old_cat_sort_count: 'الأكثر كتبًا',
    old_cat_sort_name: 'أبجدي',
    prof_title: 'ملفات المكتبات المفحوصة',
    prof_none: '— لا ملف —',
    prof_load: 'تحميل',
    prof_save: 'حفظ باسم…',
    prof_del: 'حذف',
    prof_hint: 'احفظ فحص المكتبة باسم، فيُحمَّل بعدها بضغطة بدل أن يُقرأ المجلد من جديد. ولو تغيّر المجلد أو مكتبتك نُبّهت، والتحميل يظل يعمل.',
    prof_empty: 'لا ملفات محفوظة بعد',
    prof_pick: 'اختر ملفًا من القائمة',
    prof_bad: 'الملف لا يحمل فهرسًا صالحًا',
    prof_loaded: 'حُمّل الملف «{name}» — فحص من {when}',
    prof_scan_first: 'افحص مكتبة أولًا ثم احفظ الفحص',
    prof_name_ph: 'اسم الملف — مثل: مكتبة 2019',
    prof_saved: 'حُفظ الملف «{name}»',
    prof_del_ask: 'أحذف الملف «{name}»؟ الفحص نفسه يبقى في المكتبة.',
    prof_deleted: 'حُذف الملف «{name}»',
    rep_open: 'تقرير هذه العملية',
    rep_none: 'لا تقرير بعد — التقرير يُكتب مع كل استيراد أو مسح',
    fix_title: 'صيانة ما بعد الاستيراد',
    fix_authors_hint: 'المؤلف الجديد تُكتب له صفوفُه في قاعدة البيانات، لكن الشاملة ترتّب متصفح المؤلفين بعمود alpha، وهذا العمود يُكتب فارغًا عند الإضافة. هنا يُملأ بأرقام تالية لآخر مؤلف عندك، ويُبيَّن من لا رابط له بكتاب. جرّبها بلا كتابة أولًا.',
    fix_dry: 'تجربة بلا كتابة',
    fix_authors: 'أصلح المؤلفين الجدد',
    fix_working: 'يعمل…',
    fix_dry_done: 'تجربة: {n} مؤلفًا يحتاج الإصلاح (لم يُكتب شيء)',
    fix_done: 'أُصلح {n} مؤلفًا',
    fix_line_total: 'مؤلفون بلا alpha: {n} — أعلى قيمة عندك: {top}',
    fix_line_change: 'صفوف ستُكتب: {n} من {all} مؤلفًا',
    fix_line_links: 'مؤلفون بلا رابط author_book: {n}',
    fix_index_hint: 'والشاملة لا تقرأ متصفحَ مؤلفيها من قاعدة البيانات، بل من فهرسها في database/store/author؛ وبرنامج الاستيراد يكتب صفّ المؤلف ولا يكتب ذلك الفهرس. هذا الزر يضيف البطاقات الناقصة، ثم يقرأ الفهرس من جديد ليثبت أنها فيه. أغلق الشاملة أولًا (الفهرس مقفل وهي تعمل)، ويُؤخذ نسخٌ من مجلد الفهرس قبل الكتابة.',
    fix_index_dry: 'تجربة بلا كتابة (الفهرس)',
    fix_index: 'أضف المؤلفين إلى فهرس البرنامج',
    fix_index_dry_done: 'تجربة: {n} مؤلفًا سيُضاف (لم يُكتب شيء)',
    fix_index_done: 'أُضيف {n} مؤلفًا إلى الفهرس',
    fix_index_failed: 'لم يتم — انظر السطر أدناه',
    fix_index_line_docs: 'في الفهرس: {docs} بطاقة — وفي قاعدة البيانات: {authors} مؤلفًا',
    fix_index_line_missing: 'مؤلفون بلا بطاقة: {n}',
    fix_index_line_added: 'كُتبت: {n} بطاقة',
    fix_index_line_after: 'بعد الكتابة: {docs} بطاقة، والباقي بلا بطاقة: {n}',
    fix_index_line_backup: 'نسخة مجلد الفهرس: {path}',
    fix_index_auto: 'وأُضيف {n} مؤلفًا إلى فهرس البرنامج، فتظهر بطاقاته في متصفح مؤلفي الشاملة.',
    fix_index_noted: 'أما فهرس البرنامج فلم يُكتب فيه شيء: أغلق الشاملة ثم اضغط «أضف المؤلفين إلى فهرس البرنامج» في الأسفل.',
    fix_index_locked: 'الفهرس مقفل: الشاملة مفتوحة الآن. أغلقها كلها (ولا تتركها في شريط المهام) ثم أعد المحاولة — لم يُكتب شيء.',
    fix_sbook_hint: 'إعادة بناء فهرس اختيار كتاب (store/s_book) بأشكال الكلمات الكاملة لإصلاح بحث «ة» والهمزات بدون مسافة.',
    fix_sbook: 'تحديث فهرس أسماء الكتب (اختيار كتاب)',
    fix_sbook_done: 'تم تحديث فهرس أسماء الكتب ({n} كتاب في {s} ث)',
    fix_sbook_dry_done: 'تجربة: سيُحدَّث {n} كتاب في فهرس أسماء الكتب',
    fix_sbook_failed: 'لم يتم تحديث فهرس أسماء الكتب — انظر التفاصيل أدناه',
    per_page: 'لكل صفحة',
    select_all_matching: 'تحديد الكل',
    select_all_count: 'تحديد كل النتائج ({n})',
    sel_banner_page: 'تم تحديد {p} كتابًا في هذه الصفحة.',
    sel_banner_pick_all: 'تحديد كل الكتب المطابقة ({n})',
    sel_banner_all: 'تم تحديد كل الكتب المطابقة ({n}).',
    selected_n_books: 'تم تحديد {n} كتابًا',
    ph_cat_pick: 'اكتب اسم القسم أو اختر…',
    cat_list_title: 'عرض كل الأقسام',
    fix_mode: 'طريقة الترقيم',
    fix_mode_neighbor: 'رقم الجار الأبجدي (الأنسب)',
    fix_mode_alpha: 'ترقيم أبجدي لكل المؤلفين',
    fix_mode_append: 'أرقام في الآخر فقط',
    nuke_title: 'مكتبة جديدة من الصفر',
    nuke_hint: 'خطر: يُحذف محتوى المكتبة المتصلة، بما فيه ملفات الكتب وفهارسها. نسخة master.db لا تشمل ملفات الكتب؛ انسخ مجلد المكتبة كاملًا في مكان آخر أولًا. فهرس المؤلفين لا يُمسّ وقد يعرض أسماء قديمة. أغلق الشاملة.',
    nuke_cat: 'قسم واحد يبقى',
    nuke_confirm_lbl: 'اكتب «حذف» للتأكيد',
    nuke_go: 'امسح المكتبة',
    nuke_ask: 'تأكيد المسح النهائي للمكتبة المتصلة؟ تُحذف ملفات الكتب ولا تعيدها نسخة master.db. فهرس المؤلفين لا يُمسّ وقد يعرض أسماء قديمة. القسم الاختياري: «{cat}». أغلق الشاملة وانسخ المكتبة كاملة أولًا.',
    nuke_working: 'يمسح…',
    nuke_done: 'صارت المكتبة فارغة',
    nuke_out_books: 'كتب محذوفة: {n}',
    nuke_out_authors: 'مؤلفون محذوفون: {n}',
    nuke_out_cats: 'أقسام محذوفة: {n}',
    nuke_out_files: 'ملفات صفحات وفهارس محذوفة: {n} ({mb} ميغابايت)',
    nuke_out_backup: 'النسخة الاحتياطية: {name}',
    nuke_out_report: 'التقرير: {path}',
    nuke_open: 'مكتبة جديدة من الصفر…',
    nuke_close_app: 'أغلق الشاملة قبل هذا. وتُؤخذ نسخة احتياطية من master.db أولًا، ويُكتب تقرير بالحذف في logs/.',
    cats_filtered_note: 'مُرشَّحٌ بـ«{f}»: {n} قسمًا ليس فيه كتاب مطابق ليس في القائمة',
    cat_order_filtered: 'أظهر كل الأقسام وأزل بحث الأقسام قبل حفظ الترتيب.',
    nuke_partial: 'اكتمل حذف السجلات لكن بعض الملفات لم تُحذف: {warnings}',
    tr_cats_title: 'أقسام المكتبة التي أنقل منها',
    old_empty: 'لا كتب في هذه المجموعة.',
    old_empty_new: 'لا كتاب جديد هنا — كلها موجودة عندك أو بلا نص.',
    old_th_book: 'الكتاب في الشاملة القديمة', old_th_author: 'المؤلف', old_th_cat: 'القسم',
    old_th_bkid: 'bkid', old_th_state: 'الحالة',
    old_k_new: 'جديد', old_k_dupe: 'مكرر — في مكتبتك', old_k_edition: 'طبعة أخرى في مكتبتك',
    old_k_state: 'استُورد في مرة سابقة', old_k_missing: 'لا نص لها على هذا الجهاز',
    old_skipped_rows: 'تُخطّي {n} صفًّا تعذّرت قراءته',
    old_k_new_notext: 'جديد — وعندك سطره في الفهرس بلا نص',
    old_chip_notext: 'جديد رغم سطر في الفهرس',
    old_why_same: 'النسخة نفسها عندك بنصها', old_why_other: 'طبعة أخرى عندك بنصها',
    old_why_state: 'أخذه استيراد سابق', old_why_notext: 'عندك سطره في الفهرس فقط، بلا نص',
    old_prev_failed: 'تعذر في محاولة سابقة: {err}',
    old_text_source_structure: 'المقارنة بكتب مكتبتك التي لها نص ({n} كتابًا)',
    old_text_source_flag: 'المقارنة بكتب المكتبة حسب إشارة الفهرس ({n} كتابًا)',
    old_text_source_both: 'المقارنة بكتب مكتبتك التي لها نص ({n} كتابًا، ملفات البنية وإشارة الفهرس)',
    old_exists: 'عندك: #{id} {name}',
    old_chip_cat: 'في الفهرس', old_chip_present: 'لها نص هنا', old_chip_new: 'جديد',
    old_chip_dupe: 'مكرر — سيُتجاهل', old_chip_missing: 'بلا نص',
    old_cats: 'الأقسام القديمة: {list}',
    old_selected: 'المحدد: {n} كتابًا',
    old_run: 'ابدأ الاستيراد', old_stop: 'إيقاف',
    old_stopping: 'جارٍ الإيقاف…',
    old_running: 'الاستيراد جارٍ… يمكنك متابعة العمود في أي تبويب آخر.',
    old_run_need: 'اختر كتابًا واحدًا على الأقل.',
    old_progress: 'أُضيف {w} · تُجوهل {s} · فشل {f} — {d} من {t}',
    old_done: 'انتهى: أُضيف {w}، تُجوهل {s}، فشل {f}.',
    old_cancelled: 'أُوقف الاستيراد.',
    old_scan_cancelled: 'أُوقف الفحص.',
    old_more: 'تُعرض {shown} من {total} صفًّا — استخدم البحث أو زد التحديد.',
    old_skip_reason: 'سيُتجاهل',
    old_ready_bad: 'الشاشة غير جاهزة: {why}',
    old_backup: 'نسخة احتياطية قبل الاستيراد: {name}',
    tab_import: 'استيراد', imp_title: 'استيراد ملفات نصية — كتبٌ من ملفات وورد و txt وصفحات ويب',
    imp_hint: 'أضف ملفات (txt · rtf · docx · doc · html · zip) أو مجلدًا كاملًا، أو ملفات bok من برنامج الاستيراد، ثم «فحص الملفات» لترى ما سيخرج، ثم «استيراد»: يصير كل ملف كتابًا في المكتبة، ببطاقةٍ ومؤلفٍ وقسمٍ تختارها هنا لكل الكتب. ملفاتك لا تُحذف ولا تُعدَّل.',
    imp_pick: 'أضف ملفات من هذا الجهاز…', imp_or: 'أو',
    imp_path_ph: 'مسار مجلد أو ملف على هذا الجهاز، مثال: ~/Documents/كتب',
    imp_add_path: 'أضف من المسار', imp_clear_all: 'إفراغ القائمة',
    th_imp_name: 'الملف', th_imp_kind: 'النوع', th_imp_size: 'الحجم',
    th_imp_pages: 'الصفحات', th_imp_titles: 'العناوين',
    imp_page_chars: 'حجم الصفحة (حرفًا)', imp_title_mode: 'العناوين',
    imp_tm_auto: 'تلقائي: أنماط العناوين والسطور القصيرة',
    imp_tm_styles: 'عناوين الملف فقط', imp_tm_none: 'بلا عناوين',
    imp_author: 'المؤلف', imp_category: 'القسم', imp_date: 'السنة',
    imp_name: 'اسم الكتاب (لِكتابٍ واحد من ملفٍّ واحد)',
    imp_betaka: 'بطاقة الكتاب — تُكتب في كل الكتب المستوردة',
    imp_betaka_ph: 'مثال: مصدر الكتاب: مكتبة كذا · أو وصف المجموعة',
    imp_smallest: 'الأصغر أولًا', imp_one_book: 'كتاب واحد يجمع كل الملفات (كل ملف عنوان)',
    imp_marker_use: 'فاصل صفحات في النص:', imp_inspect: 'فحص الملفات', imp_run: 'استيراد',
    imp_empty: 'لم تُضف ملفات بعد', imp_added: 'أُضيف {n} ملفًا', imp_gone: 'أُزيل من القائمة',
    imp_found: 'وُجد {n} ملفًا في المسار', imp_none_found: 'لم يُعثر على ملفات مدعومة في هذا المسار',
    imp_scanning: 'جارٍ الفحص…', imp_running: 'جارٍ الاستيراد…',
    imp_stopping: 'جارٍ الإيقاف…', imp_cancelled: 'أُوقف الاستيراد.',
    imp_progress: 'أُضيف {w} · فشل {f} — {d} من {t}',
    imp_summary: '{n} ملفًا → {p} صفحة و{t} عنوانًا',
    imp_nothing: 'لا ملفات للاستيراد', imp_ready: 'الحجم الكلي {c} حرفًا، ورقم الكتاب القادم {id}',
    imp_done: 'أُضيف {n} كتابًا: {p} صفحة و{t} عنوانًا',
    imp_book_line: '{name} — {pages} صفحة و{titles} عنوانًا (رقم {id})',
    imp_errors: 'ملفات لم تُستورد:', imp_need_java: 'الاستيراد يحتاج جافا 21 ومجلد الأدوات (ShamelaIndex.class وجرار Lucene)، كما في بطاقة الكتاب.',
    imp_kind_text: 'نص', imp_kind_docx: 'وورد', imp_kind_doc: 'وورد قديم', imp_kind_html: 'صفحة ويب',
    imp_kind_rtf: 'RTF', imp_kind_zip: 'أرشيف مضغوط', imp_kind_bok: 'ملف bok',
    imp_bok_note: 'يُستورد ببرنامج الاستيراد (bok2shamela.py) — يحتاج access_parser',
    imp_bok_books: '{n} كتابًا داخل الملف',
    imp_skipped: 'تُرك هذا الملف:',
    imp_skipped_more: 'و{n} ملفًا آخر لم يُعرض',
    imp_allow_dup: 'اقبل نسخة ثانية من كتاب موجود (ملفات bok)',
    imp_bok_cat_note: 'ملفات bok تحفظ بطاقتها ومؤلفها من الملف نفسه؛ وما تضبطه هنا (المؤلف والقسم والسنة) يُطبَّق عليها إن كتبته.',
    imp_big_warn: 'ملفات كثيرة أو كبيرة: قد يأخذ الاستيراد دقيقة أو أكثر. لا تغلق النافذة.',
    bulk_merge: 'دمج المحدد…', merge_title: 'دمج الكتب المحددة في كتاب واحد',
    merge_hint: 'كل كتاب يصير عنوانًا (عنوانًا رئيسيًا) داخل الكتاب الجديد، وعناوينه الفرعية تحته. الصفحات تُرقَّم من جديد، والنصوص والحواشي تُنقل كما هي. الكتاب الجديد كتاب عادي في المكتبة: تسميته ومؤلفه وتصنيفه تُعدَّل بعد الدمج كأي كتاب.',
    merge_name: 'اسم الكتاب الجديد', merge_author: 'المؤلف', merge_category: 'القسم',
    merge_date: 'السنة', merge_parts: 'كل كتاب مصدر جزءًا (جزء 1، 2، 3 …)',
    merge_sources: 'الكتب الأصلية بعد الدمج:', merge_keep: 'اتركها كما هي',
    merge_hide: 'أخفِها', merge_delete: 'احذفها',
    merge_preview: 'معاينة', merge_run: 'دمج', merge_need_two: 'اختر كتابين على الأقل للدمج',
    merge_order: 'ترتيب الكتب داخل الكتاب الجديد (بالأسهم)',
    merge_up: 'أعلى', merge_down: 'أسفل', merge_remove: 'أخرجه من الدمج',
    merge_counts: '{b} كتابًا → {p} صفحة و{t} عنوانًا (منها {h} عنوانًا رئيسيًا)',
    merge_empty: 'تنبيه: هذه الكتب بلا نص في الفهرس، ولا يمكن دمجها: {ids}',
    merge_confirm: 'دمج {b} كتب في كتاب واحد باسم «{n}»؟ يُضاف كتاب جديد برقم {id}.',
    merge_confirm_delete: 'الكتب الأصلية ستُحذف بعد الدمج (نصًّا وفهرسًا). متابعة؟',
    merge_done: 'أُضيف الكتاب {id} «{n}»: {p} صفحة و{t} عنوانًا',
    merge_check_ok: 'قُرئ من الفهرس بعد الكتابة ({p} صفحة)',
    merge_check_bad: 'تحذير: الفهرس أعاد {p} صفحة بدلًا من {e} — افحص الكتاب',
    merge_sources_hidden: 'أُخفيت {c} كتب أصلية', merge_sources_deleted: 'حُذفت {c} كتب أصلية',
    merge_working: 'جارٍ الدمج…', merge_need_java: 'الدمج يحتاج جافا 21 ومجلد الأدوات (ShamelaIndex.class وجرار Lucene).',
    merge_no_text: 'لا نص لهذا الكتاب في الفهرس',
    ph_new_cat: 'اسم قسم جديد', ph_author: 'مؤلف جديد أو موجود',
    ph_author_pick: 'اكتب اسمًا جديدًا، أو اختر مؤلفًا من القائمة',
    pick_author: 'قائمة', pick_author_title: 'قائمة المؤلفين الموجودين في المكتبة',
    picked_author: 'مختار: {n} (رقم {id})', typed_is_new: 'سيُنشأ مؤلف جديد بهذا الاسم',
    ph_death: 'الوفاة: 1443 / معاصر',
    ph_author_search: 'بحث عن مؤلف', only_empty: 'بلا كتب فقط',
    apply_order: 'تطبيق ترتيبي', restore_dates: 'إرجاع التواريخ الحقيقية', alpha: 'ترتيب أبجدي',
    drag_hint_short: '— اسحب لتغيير الموضع', rerun_check: 'إعادة الفحص',
    reload_log: 'تحديث سجل الأخطاء', log_title: 'سجل الأخطاء (editor.log)',
    sec_main: 'البيانات الأساسية', sec_author: 'المؤلف', sec_publish: 'النشر والظهور',
    sec_details: 'تفاصيل الكتاب', sec_meta: 'بيانات إضافية', sec_betaka: 'بطاقة الكتاب',
    unknown: 'غير معروف',
    new_author: 'أو مؤلف جديد', death: 'سنة الوفاة', apply: 'تطبيق',
    load: 'تحميل', selected: 'محدد', clear: 'إلغاء التحديد',
    move_to: 'نقل إلى القسم', set_author: 'تعيين المؤلف', hide: 'إخفاء', unhide: 'إظهار',
    append: 'إلحاق بآخر القسم', refresh_index: 'تحديث الفهرسة',
    index_done: 'حُدِّث الفهرس لـ {c} كتابًا', index_off: 'الفهرسة غير متاحة (جافا/الأدوات)',
    backup_taken: 'أُخذت نسخة: {n}', backup_none: 'لا نسخة (تعديل بلا تغيير؟)',
    backup_created: 'نسخة جديدة: {n}', backup_restored: 'استُعيدت النسخة {n}',
    integrity_run: 'إعادة الفحص',
    chk_no_author: 'كتب بلا سجل مؤلف (لا تظهر في القوائم)', chk_no_author_s: 'البرنامج يصل جدول الكتب بالمؤلفين، فما ليس له مؤلف لا يظهر.',
    chk_no_category: 'كتب في قسم غير موجود', chk_no_category_s: 'قسمها محذوف — عيّن لها قسمًا صحيحًا.',
    chk_empty_category: 'أقسام فارغة', chk_empty_category_s: 'يمكن حذفها بلا خطر.',
    chk_no_file: 'كتب بلا ملف بنية', chk_no_file_s: 'الكتاب موجود في الفهرس ولا يُفتح — أعد تثبيته.',
    chk_unused_author: 'مؤلفون بلا كتب', chk_unused_author_s: 'يمكن حذفهم أو دمجهم.',
    chk_duplicates: 'تكرار (اسم + مؤلف)', chk_duplicates_s: 'قد تكون طبعات مختلفة — راجعها قبل الحذف.',
    locked_warn: 'قاعدة البيانات مقفلة: أغلق الشاملة ثم أعد المحاولة.',
    closed_reminder: 'أغلق برنامج الشاملة قبل الحفظ، ثم أعد تشغيله بعد التعديل ليرى التغييرات.',
    show: 'عرض', view_books: 'كتبه', settings_saved: 'حُفظت الإعدادات',
    keep: 'عدد النسخ المحفوظة', auto_index: 'تحديث فهرس البحث تلقائيًا',
    now: 'خذ نسخة الآن', restore: 'استعادة', size: 'الحجم', time: 'الوقت', file_col: 'الملف',
    no_backups: 'لا نسخ بعد.', tools_ok: 'الأدوات وجافا متاحة', tools_off: 'بلا تحديث فهرس (جافا/الأدوات غير موجودة)',
    sort_label: 'ترتيبك أنت', app_label: 'ما يعرضه البرنامج الآن',
    drag_hint: 'اسحب لتغيير الموضع',
    cand_title: 'مجلدات محتملة',
    need_sel: 'حدّد كتابًا واحدًا على الأقل',
    author_created: 'أُنشئ المؤلف {n} ({id})',
    author_reused: 'المؤلف موجود مسبقًا: {n} ({id})',
    death_set: 'الوفاة: {d}',
    similar_authors: 'مؤلفون بأسماء متشابهة — انتبه للتكرار:',
    enter_name: 'اكتب الاسم', new_cat_name: 'اسم القسم الجديد',
    log_empty: 'لا أخطاء مسجلة — جيد.',
    confirm_delete_books: 'حذف {c} كتابًا من المكتبة نهائيًا (الصفوف وملفات البنية والفهرس)؟ النسخة الاحتياطية محفوظة.',
    deleted_books: 'حُذف {c} كتابًا',
    auth_sort_alpha: 'أبجديًا',
    auth_sort_death: 'حسب الوفيات',
    auth_sort_books: 'الأكثر كتبًا',
    auth_new_name: 'اسم مؤلف جديد…',
    auth_add_btn: 'إضافة مؤلف',
    auth_pick_prompt: 'اختر مؤلفًا من القائمة لعرض ترجمته وكتبه',
    auth_open_lib: 'تصفح في المكتبة',
    auth_copy: 'نسخ',
    auth_copied: 'نُسخت بيانات المؤلف وكتبه',
    auth_death_guide: 'صيغ الوفاة في الشاملة: سنة هجرية (468)، أو تقريبية (نحو 168 / بعد 355)، أو قرن (ق 4)، أو ميلادية (2011 م / 540 م)، أو قبل الميلاد (15 ق م)، أو اكتب «معاصر» / اتركه فارغًا.',
    auth_bio_title: 'بطاقة وترجمة المؤلف',
    auth_bio_ph: 'ترجمة المؤلف في فهرس البرنامج (store/author)…',
    auth_bio_save: 'حفظ الترجمة',
    auth_bio_saved: 'حُفظت ترجمة المؤلف في الفهرس',
    auth_bio_in_store: 'من فهرس البرنامج',
    auth_bio_empty: 'لا توجد ترجمة محفوظة بعد',
    auth_bio_no_java: 'تحتاج جافا 21 وفهرس store/author',
    auth_bio_loading: 'يقرأ الترجمة…',
    auth_books_title: 'كتب المؤلف',
    auth_books_filter: 'تصفية كتب هذا المؤلف…',
    auth_move_book: 'نقل لمؤلف…',
    auth_move_selected: 'نقل المحدد إلى مؤلف آخر…',
    auth_coauthor: 'مشارك',
    auth_move_modal_title: 'نقل إلى مؤلف آخر',
    auth_merge_modal_title: 'دمج مؤلف في مؤلف آخر',
    auth_move_pick_lbl: 'ابحث واختر المؤلف الهدف',
    auth_move_or_new: 'أو أنشئ مؤلفًا جديدًا لنقل الكتب إليه:',
    auth_move_replace_all: 'اجعله المؤلف الوحيد للكتاب (إزالة المشاركين الآخرين إن وجدوا)',
    auth_move_confirm: 'تنفيذ النقل',
    auth_merge_confirm: 'تنفيذ الدمج',
    auth_move_banner_one: 'نقل كتاب «{b}» من «{a}» إلى المؤلف الجديد:',
    auth_move_banner_many: 'نقل {c} كتب من «{a}» إلى المؤلف الجديد:',
    auth_merge_banner: 'دمج «{a}» ({c} كتاب) في المؤلف الهدف — ستنتقل كل كتبه ويُحذف السجل القديم:',
    auth_move_need_target: 'اختر مؤلفًا من القائمة أو اكتب اسم مؤلف جديد',
    auth_moved_done: 'نُقل {c} كتاب إلى «{n}»',
    auth_merged_done: 'دُمج «{a}» في «{b}» ({c} كتاب)',
    auth_empty_books: 'لا توجد كتب مسجلة لهذا المؤلف',
    auth_num_sort: 'رقم الترتيب: {n}',
    auth_death_unknown: 'معاصر / غير معروف',
  },
  en: {
    nav_library: 'Library', pane_cats: 'Categories', pane_books: 'Books in the category',
    rail_note: 'Close Shamela before saving', all_books: 'All books',
    cat_search: 'Search the categories…', global_ph: 'Search every book… (Enter)',
    books_search: 'Search this category — title, author or id',
    book_open: 'Open', theme_dark: 'Dark mode', theme_light: 'Light mode',
    index_ready: 'index ready', index_off_chip: 'index off',
    tab_categories: 'Categories', tab_books: 'Books', tab_authors: 'Authors',
    tab_order: 'Book order', tab_integrity: 'Health check', tab_backups: 'Backups',
    connect_title: 'Choose the Shamela folder', connect_go: 'Connect',
    connect_hint: 'The folder that holds <code>database/master.db</code>. Keep the Shamela program closed while editing.',
    cat_title: 'Categories and their order',
    cat_hint: 'Drag the categories (or use the arrows), then press “Save order”. The program reads the order from the category_order column.',
    cat_add: 'Add category', cat_save: 'Save order', cat_alpha: 'Alphabetical',
    books_title: 'Books',
    books_hint: 'Tick books to run a bulk action, or click a book to edit its details.',
    search: 'Search',
    auth_title: 'Authors',
    auth_hint: 'Edit the name or the death year. Renaming an author relabels all his books. Merge removes duplicates.',
    order_title: 'Order of the books inside a category',
    order_warn: 'The program always sorts a category by publish year, then author, then title. To force your own order the editor writes the position numbers into the publish-year field, so the book card shows “تاريخ النشر بالشاملة: 1, 2, 3…” instead of the real year. The real year is saved and “Restore dates” brings it back.',
    int_title: 'Library health check',
    int_hint: 'Problems that hide books or cause duplicates. Click a number to list the books.',
    bak_title: 'Backups and undo',
    bak_hint: 'A full copy of master.db is taken before every edit. Restoring a copy puts the library back exactly as it was.',
    app_title: 'Shamela editor', books: 'books', categories: 'categories', authors: 'authors',
    not_connected: 'not connected', rename: 'Rename', del: 'Delete', merge: 'Merge into…',
    up: 'Up', down: 'Down', order_badge: 'forced order',
    save: 'Save', cancel: 'Cancel', close: 'Close', edit: 'Edit',
    saved: 'Saved', failed: 'Failed', no_rows: 'Nothing found',
    empty_cat: 'No books in this category', all_cats: '— all categories —',
    confirm_del_cat: 'Delete the category “{n}”?',
    confirm_del_cat_books: '“{n}” still holds {c} books. Choose a category to move them to (or cancel).',
    confirm_merge_cat: 'Merge “{a}” into “{b}”? All its books move over.',
    confirm_apply_order: 'Apply your order to “{n}”? Publish years 1…{c} will be written for these books; the real years are saved.',
    confirm_restore: 'Restore the real years for every book of this category?',
    confirm_del_author: 'Delete the author “{n}”?',
    confirm_merge_author: 'Merge “{a}” into “{b}”? All his books move to “{b}”.',
    confirm_restore_backup: 'Restore the backup {n}? The current library is replaced (a copy of the current state is taken first).',
    confirm_save_book: 'Save the changes to book {n}?',
    forced: 'forced', not_forced: 'natural order',
    applied: 'Order applied ({c} books)', restored: 'Dates restored ({c})',
    name: 'Name', author: 'Author', category: 'Category', date: 'Publish year',
    true_date: 'Real year', hidden: 'Hidden', printed: 'Printed',
    meta: 'meta_data', pages: 'Pages', titles: 'Titles',
    file: 'Structure file', yes: 'yes', no: 'no', missing: 'missing',
    betaka: 'Book card (بطاقة)', betaka_need_java: 'Editing the card needs Java (not found).',
    betaka_note: 'The card lives in the search index and is written there directly.',
    pick_author: 'Find the author', create_author: 'Create author', new_cat: 'new category',
    death_hint: '1443 · بعد 272 · ق 4 · معاصر', forced_cats: 'Categories with a forced order',
    th_id: '#', th_book_name: 'Book title', th_author: 'Author', th_category: 'Category',
    th_year: 'Year', th_name: 'Name', th_death_text: 'Death (text)', th_death_num: 'Number',
    th_books: 'Books',
    opt_hidden_no: 'visible only', opt_hidden_all: 'all', opt_hidden_only: 'hidden only',
    opt_text_all: 'all books', opt_text_in: 'in the library only', opt_text_out: 'missing only',
    text_chip: 'in the library', text_missing: 'no text', no_text: 'no text',
    text_flag_note: 'the book folder is missing — status taken from the catalogue flag (major_ondisk)',
    opt_order_id: 'book id', opt_order_name: 'title', opt_order_date: 'date', opt_order_author: 'author',
    prev: '‹ Previous', next: 'Next ›',
    bulk_move: 'Move', bulk_assign: 'Set', bulk_hide: 'Hide', bulk_show: 'Show',
    bulk_append: 'Append to the end', bulk_index: 'Refresh the index', bulk_delete: 'Delete',
    bulk_clear: 'Clear selection', save_changes: 'Save the changes',
    tab_old: 'Old library',
    tab_transfer: 'Transfer',
    tr_title: 'Move books from another Shamela library (v4) into this one',
    tr_hint: 'Point the editor at another library folder (the one holding database/master.db). It reads that library\'s catalogue and text and writes NOTHING there — that copy does not even have to be closed. It then shows what you do not have (to move), what you already have or transferred earlier (duplicate, skipped), and what has no text in the source. What you tick is written here in parallel: the author and category are matched BY NAME (created only when missing), and the text, book card, and structure come across. Close THIS library (the Shamela) before moving: the transfer writes into its index.',
    tr_path_ph: 'e.g.  D:\\Shamela2   or   ~/shamela-other',
    tr_scan: 'Scan that library',
    tr_chip_from: 'in the source', tr_chip_text: 'with text in the source', tr_chip_new: 'to move',
    tr_chip_dupe: 'duplicate — you have it', tr_chip_notext: 'no text in the source',
    tr_chip_in_a: 'books in this library',
    tr_tab_new: 'to move ({n})',
    tr_tab_notext: 'no text ({n})',
    tr_k_new: 'to move', tr_k_dupe: 'duplicate — you have its text',
    tr_k_edition: 'another printing you have', tr_k_state: 'transferred in an earlier run',
    tr_k_notext: 'no text in the source — not moved',
    tr_pol_force: 'Duplicates already in your library: add them to the selection (a second copy)',
    tr_pol_edit: 'Other printings: add them to the selection',
    tr_pol_state: 'Transferred in an earlier run: add them to the selection',
    tr_cat_sort_source: 'Source library order',
    tr_keep_hidden: 'keep the source hidden flag',
    tr_category: 'category in this library', tr_cat_source: 'as in the source',
    tr_run: 'Move the ticked books into this library', tr_done: 'finished: {w} moved, {s} skipped, {f} failed.',
    tr_progress: '{w} moved · {s} skipped · {f} failed — {d} of {t}', tr_empty: 'nothing in this group.',
    tr_nothing_new: 'every book in that library is already yours or has no text — nothing to move.',
    old_title: 'The old Shamela library — import all of it, or just what you pick',
    old_hint: 'Give the folder of the old Shamela (the one holding Books and Files/main.mdb, or its Files or Books folder). The editor reads its catalogue and writes nothing, then shows three groups: what will be added, what will be ignored because your library already has it or an earlier run took it, and what has no text on this machine. Tick what you want and press «Start the import» — bok2shamela.py oldimport runs in the background and the progress bars repeat its own numbers, not an estimate from the screen.',
    old_path_ph: 'e.g.  C:\\Users\\HP\\Downloads\\Shamela   or   ~/shamela3',
    old_scan: 'Scan the folder', old_scan_working: 'Reading the catalogue…',
    old_scan_progress: 'read {d} of {t} catalogue rows…',
    old_nothing_new: 'every book in this folder is already in your library or has no text — nothing new to add.',
    old_pol_force: 'Duplicates already in your library: add them to the selection (a second copy)',
    old_pol_edit: 'Other printings: add them to the selection',
    old_pol_state: 'Taken by an earlier run: add them to the selection',
    old_pol_orphans: 'Also add book files with no catalogue row',
    old_tab_new: 'to add ({n})', old_tab_dupe: 'duplicates ({n})', old_tab_missing: 'no text ({n})',
    old_search_ph: 'Search the titles…',
    old_sel_all: 'All', old_sel_none: 'None',
    old_rescan: 'Scan again',
    old_cached_at: 'from the saved index — last scan: {when}',
    old_cache_hit: 'This library was scanned before — the saved index is on screen. «Scan again» reads it once more.',
    old_cats_title: 'categories of the old library',
    old_cat_search: 'search the categories…',
    old_cats_all: 'All categories',
    old_cat_note: 'pick a category to see only its books; the box beside it ticks every book in it.',
    old_cat_pick: 'tick every book of this category that can be imported',
    old_filtering: 'category: {name}',
    old_filter_off: 'all categories',
    old_cat_none: 'no category',
    old_cat_sort: 'Category order',
    old_cat_sort_source: 'the old library\'s order',
    old_cat_sort_count: 'most books',
    old_cat_sort_name: 'alphabetical',
    prof_title: 'Saved library profiles',
    prof_none: '— no profile —',
    prof_load: 'Load',
    prof_save: 'Save as…',
    prof_del: 'Delete',
    prof_hint: 'Save a scan under a name and load it with one click instead of reading the folder again. If the folder or your library changed you are told, and loading still works.',
    prof_empty: 'no profile saved yet',
    prof_pick: 'pick a profile from the list',
    prof_bad: 'that file does not hold a valid scan',
    prof_loaded: 'loaded «{name}» — scanned {when}',
    prof_scan_first: 'scan a library first, then save the scan',
    prof_name_ph: 'name the profile — e.g. library 2019',
    prof_saved: 'saved «{name}»',
    prof_del_ask: 'delete «{name}»? the scan itself stays with the library.',
    prof_deleted: 'deleted «{name}»',
    rep_open: 'the report of this run',
    rep_none: 'no report yet — one is written with every import or wipe',
    fix_title: 'After the import',
    fix_authors_hint: 'A new author is written to the database, but Shamela orders its author browser by the alpha column, and that column is written empty when an author is added. This fills it with numbers after your last author and shows which authors have no book link. Try it without writing first.',
    fix_dry: 'dry run',
    fix_authors: 'repair the new authors',
    fix_working: 'working…',
    fix_dry_done: 'dry run: {n} author(s) need it (nothing written)',
    fix_done: '{n} author(s) repaired',
    fix_line_total: 'authors without alpha: {n} — your highest value: {top}',
    fix_line_change: 'rows to write: {n} of {all} authors',
    fix_line_links: 'authors with no author_book link: {n}',
    fix_index_hint: 'The Shamela does not read its author browser from the database: it reads an index at database/store/author, and the shipped importer writes the author row without it. This button adds the missing cards, then reads the index back to prove they are in. Close the Shamela first (it holds the index open), and a copy of the index folder is taken before anything is written.',
    fix_index_dry: 'dry run (the index)',
    fix_index: 'add the authors to the app\'s index',
    fix_index_dry_done: 'dry run: {n} author(s) would be added (nothing written)',
    fix_index_done: '{n} author(s) added to the index',
    fix_index_failed: 'did not run — see the line below',
    fix_index_line_docs: 'in the index: {docs} card(s) — in the database: {authors} author(s)',
    fix_index_line_missing: 'authors with no card: {n}',
    fix_index_line_added: 'written: {n} card(s)',
    fix_index_line_after: 'after writing: {docs} card(s), still without a card: {n}',
    fix_index_line_backup: 'copy of the index folder: {path}',
    fix_index_auto: 'and {n} author(s) were added to the app\'s index, so their cards now show in its author browser.',
    fix_index_noted: 'the app\'s index was not written: close the Shamela, then press «add the authors to the app\'s index» below.',
    fix_index_locked: 'the index is locked: the Shamela is open right now. Close it completely (not just its window) and run this again — nothing was written.',
    fix_mode: 'how to number them',
    fix_mode_neighbor: 'the alphabetical neighbour\'s number (best)',
    fix_mode_alpha: 'alphabetical numbering for every author',
    fix_mode_append: 'numbers at the end only',
    nuke_title: 'A library from zero',
    nuke_hint: 'Danger: deletes content of the connected library, including book files and indexes. The master.db backup does not include book files. First copy the entire library elsewhere. The author index is not cleared and may show old names. Close Shamela.',
    nuke_cat: 'one category stays',
    nuke_confirm_lbl: 'type «delete» to confirm',
    nuke_go: 'wipe the library',
    nuke_ask: 'Permanently wipe the connected library? Book files will be deleted and the master.db backup cannot restore them. The author index is not cleared and may show old names. Optional category: «{cat}». Close Shamela and copy the entire library first.',
    nuke_working: 'wiping…',
    nuke_done: 'the library is empty now',
    nuke_out_books: 'books deleted: {n}',
    nuke_out_authors: 'authors deleted: {n}',
    nuke_out_cats: 'categories deleted: {n}',
    nuke_out_files: 'page and index files deleted: {n} ({mb} MB)',
    nuke_out_backup: 'backup: {name}',
    nuke_out_report: 'report: {path}',
    nuke_open: 'a library from zero…',
    nuke_close_app: 'Close the Shamela first. A backup of master.db is taken, and a report of what was deleted is written to logs/.',
    cats_filtered_note: 'filtered by «{f}»: {n} category(ies) with no matching book are not listed',
    cat_order_filtered: 'Show all categories and clear the category search before saving their order.',
    nuke_partial: 'Catalogue rows were deleted, but some files could not be cleared: {warnings}',
    tr_cats_title: 'categories of the source library',
    old_empty: 'nothing in this group.',
    old_empty_new: 'nothing new here — every book is already yours, or has no text.',
    old_th_book: 'Book in the old Shamela', old_th_author: 'Author', old_th_cat: 'Category',
    old_th_bkid: 'bkid', old_th_state: 'State',
    old_k_new: 'new', old_k_dupe: 'duplicate — in your library',
    old_k_edition: 'another printing in your library', old_k_state: 'taken by an earlier run',
    old_skipped_rows: '{n} catalogue row(s) had to be skipped',
    old_k_new_notext: 'new — a catalogue row carries this name, but no text',
    old_chip_notext: 'new despite a catalogue row',
    old_why_same: 'you have this printing, with its text', old_why_other: 'you have another printing, with its text',
    old_why_state: 'taken by an earlier run', old_why_notext: 'you have its row only — no text on disk',
    old_prev_failed: 'failed earlier: {err}',
    old_text_source_structure: 'compared with the {n} books of your library that have text',
    old_text_source_flag: 'compared with your library per the catalogue flag ({n} books)',
    old_text_source_both: 'compared with the {n} books of your library that have text (structure files + the catalogue flag)',
    old_k_missing: 'no text on this machine',
    old_exists: 'you have: #{id} {name}',
    old_chip_cat: 'in the catalogue', old_chip_present: 'with text here',
    old_chip_new: 'new', old_chip_dupe: 'duplicate — will be skipped', old_chip_missing: 'without text',
    old_cats: 'Old categories: {list}',
    old_selected: 'selected: {n} book(s)',
    old_run: 'Start the import', old_stop: 'Stop',
    old_stopping: 'Stopping…',
    old_running: 'Importing… you can keep working in another tab.',
    old_run_need: 'Tick at least one book.',
    old_progress: '{w} added · {s} skipped · {f} failed — {d} of {t}',
    old_done: 'finished: {w} added, {s} skipped, {f} failed.',
    old_cancelled: 'the import was stopped.',
    old_scan_cancelled: 'the scan was stopped.',
    imp_stopping: 'Stopping…', imp_cancelled: 'the import was stopped.',
    imp_progress: '{w} added · {f} failed — {d} of {t}',
    old_more: 'showing {shown} of {total} rows — narrow it with the search.',
    old_skip_reason: 'will be skipped',
    old_ready_bad: 'this screen cannot run yet: {why}',
    old_backup: 'backup before the import: {name}',
    tab_import: 'Import', imp_title: 'Import text files — books from Word, txt and web pages',
    imp_hint: 'Add files (txt · rtf · docx · doc · html · zip, or bok files from the importer) or a whole folder, press "Inspect" to see what will come out, then "Import": every file becomes a book in the library, with the card, author and category you choose here for all of them. Your files are never deleted or changed.',
    imp_pick: 'Add files from this computer…', imp_or: 'or',
    imp_path_ph: 'a folder or file on this machine, e.g. ~/Documents/books',
    imp_add_path: 'Add from that path', imp_clear_all: 'Empty the list',
    th_imp_name: 'File', th_imp_kind: 'Kind', th_imp_size: 'Size',
    th_imp_pages: 'Pages', th_imp_titles: 'Titles',
    imp_page_chars: 'Page size (characters)', imp_title_mode: 'Titles',
    imp_tm_auto: 'automatic: heading styles and short lines',
    imp_tm_styles: 'the file\'s own headings only', imp_tm_none: 'no titles',
    imp_author: 'Author', imp_category: 'Category', imp_date: 'Year',
    imp_name: 'Book name (for one book from one file)',
    imp_betaka: 'Book card — written on every imported book',
    imp_betaka_ph: 'e.g. Source: such-and-such library · or a description of the set',
    imp_smallest: 'smallest first', imp_one_book: 'one book holding all the files (each file a heading)',
    imp_marker_use: 'page separator in the text:', imp_inspect: 'Inspect the files', imp_run: 'Import',
    imp_empty: 'no files added yet', imp_added: '{n} file(s) added', imp_gone: 'removed from the list',
    imp_found: '{n} file(s) found at that path', imp_none_found: 'no supported files at that path',
    imp_scanning: 'reading…', imp_running: 'importing…',
    imp_summary: '{n} files → {p} pages and {t} titles',
    imp_nothing: 'no files to import', imp_ready: '{c} characters in all, the next book id is {id}',
    imp_done: '{n} book(s) added: {p} pages and {t} titles',
    imp_book_line: '{name} — {pages} pages and {titles} titles (id {id})',
    imp_errors: 'files that were not imported:', imp_need_java: 'importing needs java 21 and the tool folder (ShamelaIndex.class + the Lucene jars), like the book card.',
    imp_kind_text: 'text', imp_kind_docx: 'Word', imp_kind_doc: 'Word 97-2003', imp_kind_html: 'web page',
    imp_kind_rtf: 'RTF', imp_kind_zip: 'zip archive', imp_kind_bok: 'bok file',
    imp_bok_note: 'installed by the importer (bok2shamela.py) — needs access_parser',
    imp_bok_books: '{n} book(s) inside the file',
    imp_skipped: 'left out:',
    imp_skipped_more: 'and {n} more file(s) not shown',
    imp_allow_dup: 'accept a second copy of a book already in the library (bok files)',
    imp_bok_cat_note: 'a bok file keeps its own card and author; the author, category and year you set here are applied to it only if you fill them in.',
    imp_big_warn: 'many or large files: the import may take a minute or more. Do not close the window.',
    bulk_merge: 'Merge selected…', merge_title: 'Merge the selected books into one book',
    merge_hint: 'Every source book becomes a heading inside the new book, with its own sub-titles underneath. Pages are renumbered, and the text and footnotes are copied as they are. The new book is an ordinary library book: its name, author and category are edited afterwards like any other.',
    merge_name: 'Name of the new book', merge_author: 'Author', merge_category: 'Category',
    merge_date: 'Year', merge_parts: 'Each source book becomes a volume (جزء 1, 2, 3 …)',
    merge_sources: 'The source books afterwards:', merge_keep: 'leave them as they are',
    merge_hide: 'hide them', merge_delete: 'delete them',
    merge_preview: 'Preview', merge_run: 'Merge', merge_need_two: 'choose at least two books to merge',
    merge_order: 'Order inside the new book (use the arrows)',
    merge_up: 'move up', merge_down: 'move down', merge_remove: 'take out of the merge',
    merge_counts: '{b} books → {p} pages and {t} titles ({h} of them headings)',
    merge_empty: 'Careful: these books have no text in the index and cannot be merged: {ids}',
    merge_confirm: 'Merge {b} books into one book called “{n}”? A new book is added as id {id}.',
    merge_confirm_delete: 'The source books will be deleted after the merge (text and index). Continue?',
    merge_done: 'Added book {id} “{n}”: {p} pages and {t} titles',
    merge_check_ok: 'read back out of the index after writing ({p} pages)',
    merge_check_bad: 'warning: the index answers with {p} pages instead of {e} — check the book',
    merge_sources_hidden: '{c} source books hidden', merge_sources_deleted: '{c} source books deleted',
    merge_working: 'merging…', merge_need_java: 'merging needs java 21 and the tool folder (ShamelaIndex.class + the Lucene jars).',
    merge_no_text: 'this book has no text in the index',
    ph_new_cat: 'new category name', ph_author: 'new or existing author',
    ph_author_pick: 'type a new name, or pick an author from the list',
    pick_author: 'list', pick_author_title: 'the authors already in the library',
    picked_author: 'picked: {n} (id {id})', typed_is_new: 'a new author will be created with this name',
    ph_death: 'death: 1443 / معاصر',
    ph_author_search: 'search for an author', only_empty: 'without books only',
    apply_order: 'Apply my order', restore_dates: 'Restore the real dates', alpha: 'Alphabetical',
    drag_hint_short: '— drag to move', rerun_check: 'Run again',
    reload_log: 'Reload the error log', log_title: 'Error log (editor.log)',
    sec_main: 'Main data', sec_author: 'Author', sec_publish: 'Publication and display',
    sec_details: 'Book details', sec_meta: 'Extra data', sec_betaka: 'Book card',
    unknown: 'unknown',
    new_author: 'or a new author', death: 'Death year', apply: 'Apply',
    load: 'Load', selected: 'selected', clear: 'Clear selection',
    move_to: 'Move to category', set_author: 'Set author', hide: 'Hide', unhide: 'Show',
    append: 'Append to end of category', refresh_index: 'Refresh search index',
    index_done: 'Index refreshed for {c} books', index_off: 'Index refresh unavailable (java/tools)',
    backup_taken: 'Backup taken: {n}', backup_none: 'No backup (nothing changed?)',
    backup_created: 'New backup: {n}', backup_restored: 'Backup restored: {n}',
    integrity_run: 'Run again',
    chk_no_author: 'Books without an author record (never listed)', chk_no_author_s: 'The program joins books to authors, so a book without an author is invisible.',
    chk_no_category: 'Books in a missing category', chk_no_category_s: 'Their category was deleted — give them a real one.',
    chk_empty_category: 'Empty categories', chk_empty_category_s: 'Safe to delete.',
    chk_no_file: 'Books without a structure file', chk_no_file_s: 'Listed but cannot open — reinstall them.',
    chk_unused_author: 'Authors without books', chk_unused_author_s: 'Can be deleted or merged.',
    chk_duplicates: 'Duplicates (name + author)', chk_duplicates_s: 'May be different printings — check before deleting.',
    locked_warn: 'The database is locked: close Shamela and try again.',
    closed_reminder: 'Close the Shamela program before saving, then start it again so it sees your changes.',
    show: 'Show', view_books: 'His books', settings_saved: 'Settings saved',
    keep: 'Backups kept', auto_index: 'Refresh the search index automatically',
    now: 'Backup now', restore: 'Restore', size: 'Size', time: 'Time', file_col: 'File',
    no_backups: 'No backups yet.', tools_ok: 'tools and java available', tools_off: 'no index refresh (java/tools missing)',
    sort_label: 'Your order', app_label: 'What the program shows now',
    drag_hint: 'drag to move',
    cand_title: 'Possible folders',
    need_sel: 'Select at least one book',
    author_created: 'Author {n} created ({id})',
    author_reused: 'Author already existed: {n} ({id})',
    death_set: 'Death: {d}',
    similar_authors: 'Look-alike authors — watch out for duplicates:',
    enter_name: 'Type a name', new_cat_name: 'New category name',
    log_empty: 'No errors recorded — good.',
    confirm_delete_books: 'Remove {c} book(s) from the library for good (rows, structure files, index docs)? A backup is kept.',
    deleted_books: '{c} book(s) removed',
    auth_sort_alpha: 'Alphabetical',
    auth_sort_death: 'By death year',
    auth_sort_books: 'Most books',
    auth_new_name: 'New author name…',
    auth_add_btn: 'Add author',
    auth_pick_prompt: 'Select an author from the list to view their profile and books',
    auth_open_lib: 'Browse in Library',
    auth_copy: 'Copy',
    auth_copied: 'Copied author details and book list',
    auth_death_guide: 'Shamela death formats: Hijri year (468), approximate (نحو 168 / بعد 355), century (ق 4), Gregorian (2011 م / 540 م), BC (15 ق م), or leave blank / «معاصر» for contemporary.',
    auth_bio_title: 'Author card & biography',
    auth_bio_ph: 'Author biography stored in store/author…',
    auth_bio_save: 'Save biography',
    auth_bio_saved: 'Biography saved to author index',
    auth_bio_in_store: 'from store/author',
    auth_bio_empty: 'no biography yet',
    auth_bio_no_java: 'requires Java 21 & store/author',
    auth_bio_loading: 'loading…',
    auth_books_title: 'Author’s books',
    auth_books_filter: 'Filter this author’s books…',
    auth_move_book: 'Move to author…',
    auth_move_selected: 'Move selected to another author…',
    auth_coauthor: 'co-author',
    auth_move_modal_title: 'Move to another author',
    auth_merge_modal_title: 'Merge author into another',
    auth_move_pick_lbl: 'Search and pick the target author',
    auth_move_or_new: 'Or create a new author to move the books to:',
    auth_move_replace_all: 'Make this the sole author (remove any other co-authors)',
    auth_move_confirm: 'Move books',
    auth_merge_confirm: 'Merge author',
    auth_move_banner_one: 'Move “{b}” from “{a}” to:',
    auth_move_banner_many: 'Move {c} book(s) from “{a}” to:',
    auth_merge_banner: 'Merge “{a}” ({c} book(s)) into another author — all books move and the old author record is removed:',
    auth_move_need_target: 'Pick an existing author or type a new author name',
    auth_moved_done: 'Moved {c} book(s) to “{n}”',
    auth_merged_done: 'Merged “{a}” into “{b}” ({c} book(s))',
    auth_empty_books: 'No books linked to this author',
    auth_num_sort: 'Sort number: {n}',
    auth_death_unknown: 'contemporary',
    fix_sbook_hint: 'Fast-rebuild Shamela’s book-picker index (store/s_book) with whole-word forms so searches with ة/hamza work without a trailing space.',
    fix_sbook: 'Rebuild book-name search index (s_book)',
    fix_sbook_done: 'Updated s_book ({n} books in {s}s)',
    fix_sbook_dry_done: 'Dry run: would update {n} books in s_book',
    fix_sbook_failed: 's_book rebuild failed — see details below',
    per_page: 'Per page',
    select_all_matching: 'Select all',
    select_all_count: 'Select all matching ({n})',
    sel_banner_page: 'Selected {p} book(s) on this page.',
    sel_banner_pick_all: 'Select all {n} matching books',
    sel_banner_all: 'All {n} matching books are selected.',
    selected_n_books: 'Selected {n} books',
    ph_cat_pick: 'Type a category or pick…',
    cat_list_title: 'Show all categories',
  }
};

let LANG = localStorage.getItem('shamela-editor-lang') || 'ar';
const t = (key, vars) => {
  let s = (I18N[LANG] && I18N[LANG][key]) || (I18N.en[key]) || key;
  if (vars) for (const k in vars) s = s.replaceAll('{' + k + '}', vars[k]);
  return s;
};

/* ------------------------------------------------------------------ utils */
const $ = sel => document.querySelector(sel);
const esc = s => String(s == null ? '' : s)
  .replaceAll('&', '&amp;').replaceAll('<', '&lt;').replaceAll('>', '&gt;')
  .replaceAll('"', '&quot;');

function toast(msg, kind) {
  const box = $('#toast');
  const div = document.createElement('div');
  div.className = kind || '';
  div.textContent = msg;
  box.appendChild(div);
  setTimeout(() => div.remove(), kind === 'err' ? 7000 : 3800);
}

async function api(path, method, body) {
  const opt = { method: method || 'GET', headers: {} };
  if (body !== undefined) {
    opt.headers['Content-Type'] = 'application/json';
    opt.body = JSON.stringify(body);
  }
  const res = await fetch(path, opt);
  let data = {};
  try { data = await res.json(); } catch (e) { /* ignore */ }
  if (!res.ok || data.ok === false) throw new Error(data.error || ('HTTP ' + res.status));
  return data;
}

const LIMIT_KEY = 'shamela-editor-books-limit';
const savedBooksLimit = (() => {
  const n = Number(localStorage.getItem(LIMIT_KEY) || 100);
  return (Number.isFinite(n) && n >= 50 && n <= 5000) ? n : 100;
})();

const state = {
  info: null, categories: [], selection: new Set(),
  old: { data: null, tab: 'new', sel: new Set(), job: null, poll: null },
  tr: { data: null, tab: 'new', sel: new Set(), job: null, poll: null },
  books: { rows: [], total: 0, offset: 0, limit: savedBooksLimit, author: null },
  authors: {
    rows: [], total: 0, offset: 0, limit: 200, order: 'alpha',
    selectedId: null, detail: null, card: null, bookSel: new Set(), move: null
  },
  order: null, authorPick: null, book: null
};

/* ------------------------------------------------------------- sortable */
function makeSortable(list, onDrop) {
  let dragged = null;
  list.querySelectorAll('li[draggable]').forEach(li => {
    li.addEventListener('dragstart', e => {
      dragged = li; li.classList.add('drag');
      e.dataTransfer.effectAllowed = 'move';
      try { e.dataTransfer.setData('text/plain', li.dataset.id); } catch (err) {}
    });
    li.addEventListener('dragend', () => { li.classList.remove('drag'); onDrop && onDrop(); });
    li.addEventListener('dragover', e => {
      e.preventDefault();
      if (!dragged || dragged === li) return;
      const rect = li.getBoundingClientRect();
      const after = (e.clientY - rect.top) > rect.height / 2;
      li.classList.add('over');
      list.insertBefore(dragged, after ? li.nextSibling : li);
    });
    li.addEventListener('dragleave', () => li.classList.remove('over'));
    li.addEventListener('drop', e => { e.preventDefault(); li.classList.remove('over'); });
  });
}

/* ---------------------------------------------------------------- boot */
const THEME_KEY = 'shamela-editor-theme';
const ICON_SUN = '<svg viewBox="0 0 24 24" width="17" height="17" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="4.2"/><path d="M12 3v2M12 19v2M3 12h2M19 12h2M5.6 5.6 7 7M17 17l1.4 1.4M18.4 5.6 17 7M7 17l-1.4 1.4"/></svg>';
const ICON_MOON = '<svg viewBox="0 0 24 24" width="17" height="17" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M20 14.5A8.5 8.5 0 1 1 9.5 4a6.8 6.8 0 0 0 10.5 10.5z"/></svg>';

function applyTheme(theme) {
  document.documentElement.dataset.theme = theme;
  const btn = document.getElementById('themebtn');
  if (btn) {
    btn.innerHTML = theme === 'dark' ? ICON_SUN : ICON_MOON;
    btn.title = theme === 'dark' ? t('theme_light') : t('theme_dark');
  }
}

async function boot() {
  $('#ver').textContent = '';
  applyTheme(localStorage.getItem(THEME_KEY) || 'light');
  document.documentElement.lang = LANG;
  document.documentElement.dir = LANG === 'ar' ? 'rtl' : 'ltr';
  document.body.className = LANG === 'ar' ? 'rtl' : 'ltr';
  $('#langbtn').textContent = LANG === 'ar' ? 'English' : 'العربية';
  $('#globalq').placeholder = t('global_ph');
  $('#fq').placeholder = t('books_search');
  $('#catq').placeholder = t('cat_search');
  applyLabels();
  let info;
  try { info = await api('/api/info'); } catch (e) { toast(e.message, 'err'); return; }
  if (!info.connected) return showConnect(info);
  state.info = info;
  $('#ver').textContent = info.version || '';
  document.title = `محرر الشاملة ${info.version || ''} — Shamela Editor`;
  document.documentElement.dataset.version = info.version || '';
  renderHeader();
  await loadCategories();
  switchTab('library');
}

function applyLabels() {
  document.querySelectorAll('[data-i18n]').forEach(node => {
    const key = node.dataset.i18n;
    const html = t(key);
    node.innerHTML = html;
  });
  document.querySelectorAll('[data-i18n-ph]').forEach(node => {
    node.placeholder = t(node.dataset.i18nPh);
  });
  document.querySelectorAll('[data-i18n-title]').forEach(node => {
    node.title = t(node.dataset.i18nTitle);
  });
}

function renderHeader() {
  const i = state.info;
  $('#libpill').textContent = i.app_home.replace(/^\/home\//, '~/');
  $('#libpill').title = i.master;
  $('#countpill').textContent = `${i.counts.books} ${t('books')} · ${i.counts.categories} ${t('categories')} · ${i.counts.authors} ${t('authors')}`;
  $('#c_cat').textContent = i.counts.categories;
  const booksTab = document.querySelector('nav.tabs button[data-tab="library"] .count');
  if (booksTab) booksTab.textContent = i.counts.books;
  $('#c_auth').textContent = i.counts.authors;
  const tchip = $('#textchip');
  if (tchip && i.text) {
    tchip.textContent = `${i.text.in} ${t('text_chip')}`;
    tchip.title = i.text.source === 'structure'
      ? `${i.text.in} ${t('text_chip')} · ${i.text.out} ${t('text_missing')}`
      : t('text_flag_note');
  }
  const chip = $('#chip_index');
  if (chip) {
    chip.className = 'chip status ' + (i.index_available ? 'ok' : 'off');
    chip.innerHTML = `<span class="dot"></span>${i.index_available ? t('index_ready') : t('index_off_chip')}`;
    chip.title = i.index_available
      ? `java ${i.java_major || '?'} — ${i.tools || ''}`
      : (i.java ? `java ${i.java_major}` : 'java') + ' — ./run.sh --diagnose';
  }
}

function showConnect(info) {
  $('#connect').style.display = '';
  document.querySelectorAll('.tabpane').forEach(p => p.style.display = 'none');
  document.querySelector('nav.tabs').style.display = 'none';
  const box = $('#candidates');
  box.innerHTML = `<p class="small">${t('cand_title')}</p>` + (info.candidates || [])
    .map(c => `<div class="row" style="margin-bottom:6px">
        <code>${esc(c)}</code>
        <button class="btn small" data-path="${esc(c)}">${t('connect_go')}</button></div>`).join('');
  box.querySelectorAll('button[data-path]').forEach(b => b.onclick = () => connectTo(b.dataset.path));
  $('#connectbtn').onclick = () => connectTo($('#connectpath').value.trim());
}

async function connectTo(path) {
  if (!path) return toast(t('enter_name'), 'err');
  try {
    await api('/api/connect', 'POST', { app_home: path });
    location.reload();
  } catch (e) { toast(e.message, 'err'); }
}

/* --------------------------------------------------------------- tabs */
function switchTab(name, opts) {
  // the old two separate views (categories / books) are now the single three-pane library
  if (name === 'categories' || name === 'books') name = 'library';
  document.querySelectorAll('nav.tabs button').forEach(b =>
    b.classList.toggle('active', b.dataset.tab === name));
  document.querySelectorAll('.tabpane').forEach(p =>
    p.style.display = p.id === 'tab-' + name ? '' : 'none');
  if (name === 'library') {
    loadCategories();
    if (!opts || !opts.keepBooks) loadBooks(state.books.offset || 0);
  }
  if (name === 'authors') loadAuthors(state.authors.offset || 0, state.authors.selectedId != null);
  if (name === 'order') initOrder();
  if (name === 'import') initImport();
  if (name === 'old') initOld();
  if (name === 'transfer') { initTransfer(); trFillCategories(); }
  if (name === 'integrity') loadIntegrity();
  if (name === 'backups') loadBackups();
}

document.querySelectorAll('nav.tabs button').forEach(b => b.onclick = () => switchTab(b.dataset.tab));
$('#langbtn').onclick = () => {
  LANG = LANG === 'ar' ? 'en' : 'ar';
  localStorage.setItem('shamela-editor-lang', LANG);
  relang();                       // 4.10.1: the button toggled the setting and stopped there
};

/* Repaint the whole window in the other language, without losing what is on it:
   every [data-i18n] label, the placeholders, the direction, the counters, and the
   tables the current tab drew from state. */
function relang() {
  document.documentElement.lang = LANG;
  document.documentElement.dir = LANG === 'ar' ? 'rtl' : 'ltr';
  document.body.className = LANG === 'ar' ? 'rtl' : 'ltr';
  $('#langbtn').textContent = LANG === 'ar' ? 'English' : 'العربية';
  if (state.info) {
    document.title = LANG === 'ar'
      ? `محرر الشاملة ${state.info.version || ''} — Shamela Editor`
      : `Shamela editor ${state.info.version || ''} — محرر الشاملة`;
  }
  $('#globalq').placeholder = t('global_ph');
  $('#fq').placeholder = t('books_search');
  $('#catq').placeholder = t('cat_search');
  applyLabels();
  try {
    if (state.info) renderHeader();
    renderCategories();
    if (state.books.rows.length) loadBooks(state.books.offset || 0);
    if (state.old && state.old.data) oldRender();
    if (state.tr && state.tr.data) trRender();
    const active = document.querySelector('nav.tabs button.active');
    const tab = active ? active.dataset.tab : 'library';
    if (tab === 'authors') loadAuthors(state.authors.offset || 0, true);
    if (tab === 'order') loadOrder();
    if (tab === 'integrity') loadIntegrity();
    if (tab === 'backups') loadBackups();
    if (tab === 'import' && document.querySelector('#imptbody')) impRender();
  } catch (err) {
    // a half-drawn table beats a frozen window: repaint from the server instead
    console.warn('relang:', err);
    location.reload();
  }
}

/* ------------------------------------------------- top bar / pane extras */
$('#themebtn').onclick = () => {
  const next = document.documentElement.dataset.theme === 'dark' ? 'light' : 'dark';
  localStorage.setItem(THEME_KEY, next);
  applyTheme(next);
};

$('#catq').oninput = () => renderCategories();

$('#globalq').onkeydown = ev => {
  if (ev.key !== 'Enter') return;
  const q = ev.target.value.trim();
  if (!q) return;
  $('#fq').value = q;
  $('#fcat').value = 'all';
  switchTab('library');
  selectCategory('all');
};

document.addEventListener('keydown', ev => {
  if (ev.key === '/' && !/^(INPUT|TEXTAREA|SELECT)$/.test(document.activeElement.tagName)) {
    ev.preventDefault();
    $('#globalq').focus();
  }
  if (ev.key === 'Escape') {
    if ($('#authmovedlg') && $('#authmovedlg').style.display !== 'none') {
      closeAuthMoveDlg();
      return;
    }
    if (!$('#drawer').classList.contains('hidden')) {
      showCard(false); state.book = null;
    }
  }
});

/* --------------------------------------------------------- categories */
let catDirty = false;

/* 4.11.14: the category column answers about the SAME books as the book column.
   Choosing «في المكتبة فقط» used to narrow the books list only: the categories kept their
   full counts, so a category with no text at all still read «37» and opened on an empty
   list. The filter now travels to /api/categories as well, the counts are recomputed from
   the same set of ids, and a category with nothing left in it is not drawn at all. */
function catFilter() {
  const el = $('#ftext');
  return el && el.value && el.value !== 'all' ? el.value : 'all';
}

let categoryRequest = 0;
async function loadCategories() {
  const request = ++categoryRequest;
  const text = catFilter();
  const data = await api('/api/categories' + (text === 'all' ? '' : '?text=' + encodeURIComponent(text)));
  if (request !== categoryRequest || text !== catFilter()) return;
  state.categories = data.categories;
  state.catFilter = data.text_filter || 'all';
  state.catSource = data.text_source || 'structure';
  state.catTotal = data.total || 0;
  state.categoriesAll = data.categories.map(c => ({...c, books: c.all_books}));

  /* the chosen category may have just vanished under the filter — step back to «كل الكتب»
     instead of leaving an empty pane titled with a category that is no longer listed */
  const keep = $('#fcat').value || 'all';
  const shown = state.categories.filter(c => state.catFilter === 'all' || c.books > 0);
  if (keep !== 'all' && state.catFilter !== 'all'
      && !shown.some(c => String(c.category_id) === String(keep))) {
    $('#fcat').value = 'all';
  }
  renderCategories();
  fillCategorySelects();
  if (data.orphan_books) toast(`${data.orphan_books} ${t('chk_no_category')}`, 'err');
}

function fillCategorySelects() {
  /* the dropdowns (bulk move, order, import) keep the FULL list even while the column is
     filtered: a category with no text today is still a legal destination for a book */
  const source = (state.catFilter && state.catFilter !== 'all' && state.categoriesAll)
    ? state.categoriesAll : state.categories;
  const opts = source.map(c =>
    `<option value="${c.category_id}">${esc(c.category_name)} (${c.books})</option>`).join('');
  const keep = $('#fcat').value || 'all';
  const keepO = $('#ocat').value;
  $('#fcat').innerHTML = `<option value="all">${t('all_books')}</option>` + opts;
  $('#fcat').value = keep;
  $('#bulkcat').innerHTML = opts;
  $('#ocat').innerHTML = opts;
  if ($('#impcat')) {
    const keepImp = $('#impcat').value;
    $('#impcat').innerHTML = opts;
    if (keepImp) $('#impcat').value = keepImp;
  }
  if (keepO) $('#ocat').value = keepO;
  const cat = state.categories.find(c => String(c.category_id) === String(keep));
  const title = $('#pane-cat-title');
  if (title) title.textContent = keep === 'all' ? t('all_books') : (cat ? cat.category_name : '—');
  syncBulkCatDisplay();
}

function renderCategories() {
  const list = $('#catlist');
  const q = ($('#catq') ? $('#catq').value : '').trim();
  const keep = $('#fcat').value || 'all';
  const filtering = state.catFilter && state.catFilter !== 'all';
  const visible = state.categories.filter(c => !filtering || c.books > 0);
  const hiddenByFilter = state.categories.length - visible.length;
  $('#c_cat').textContent = filtering
    ? `${visible.length}/${state.categories.length}` : state.categories.length;
  $('#c_cat').title = filtering
    ? t('cats_filtered_note', { n: hiddenByFilter,
        f: t(state.catFilter === 'in' ? 'opt_text_in' : 'opt_text_out') })
    : '';

  const rows = visible.filter(c => !q || c.category_name.includes(q));
  const allRow = `
    <li data-id="all" class="${keep === 'all' ? 'active' : ''}">
      <span class="pos">◆</span>
      <span class="nm">${t('all_books')}</span>
      <span class="au">${state.catTotal != null ? state.catTotal : state.categories.reduce((n, c) => n + c.books, 0)}</span>
    </li>`;
  list.innerHTML = allRow + rows.map(c => `
    <li draggable="${!filtering && !q}" data-id="${c.category_id}" class="${String(keep) === String(c.category_id) ? 'active' : ''}">
      <span class="pos">${c.category_order ?? ''}</span>
      <span class="nm">${esc(c.category_name)}
        ${c.forced_order ? `<span class="badge gold">${t('forced')}</span>` : ''}</span>
      <span class="au">${c.books}</span>
      <span class="arrows">
        <button class="btn small" data-act="up" title="${t('up')}">↑</button>
        <button class="btn small" data-act="down" title="${t('down')}">↓</button>
        <button class="btn small" data-act="rename" title="${t('rename')}">✎</button>
        <button class="btn small" data-act="merge" title="${t('merge')}">⇤</button>
        <button class="btn small danger" data-act="delete" title="${t('del')}">✕</button>
      </span>
    </li>`).join('');

  if (!filtering && !q) makeSortable(list, () => { catDirty = true; $('#catstatus').textContent = t('save') + '?'; });

  list.querySelectorAll('li').forEach(li => {
    const id = li.dataset.id;
    li.querySelectorAll('button[data-act]').forEach(btn => btn.onclick = ev => {
      ev.stopPropagation();
      const act = btn.dataset.act;
      if (act === 'up' || act === 'down') {
        if (filtering || q) return toast(t('cat_order_filtered'), 'err');
        const other = act === 'up' ? li.previousElementSibling : li.nextElementSibling;
        if (!other || other.dataset.id === 'all') return;
        if (act === 'up') list.insertBefore(li, other);
        else list.insertBefore(other, li);
        catDirty = true;
        $('#catstatus').textContent = t('save') + '?';
      } else if (act === 'rename') return renameCategory(Number(id));
      else if (act === 'delete') return deleteCategory(Number(id));
      else if (act === 'merge') return mergeCategory(Number(id));
    });
    if (id === 'all') { li.onclick = () => selectCategory('all'); return; }
    li.onclick = ev => { if (ev.target.tagName === 'BUTTON') return; selectCategory(Number(id)); };
  });
}

function selectCategory(id) {
  $('#fcat').value = String(id);
  state.books.author = null;
  const cat = state.categories.find(c => String(c.category_id) === String(id));
  const label = id === 'all' ? t('all_books') : (cat ? cat.category_name : '—');
  const title = $('#pane-cat-title');
  if (title) title.textContent = label;
  $('#catlist').querySelectorAll('li').forEach(li =>
    li.classList.toggle('active', String(li.dataset.id) === String(id)));
  state.selection.clear();
  loadBooks(0);
}

async function renameCategory(id) {
  const cat = state.categories.find(c => c.category_id === id);
  const name = prompt(t('rename'), cat ? cat.category_name : '');
  if (!name) return;
  await run(async () => {
    const r = await api('/api/category', 'POST', { action: 'rename', id, name });
    toast(t('saved')); return r;
  });
  loadCategories();
}

async function deleteCategory(id, moveTo) {
  const cat = state.categories.find(c => c.category_id === id);
  if (!cat) return;
  const totalBooks = cat.all_books == null ? cat.books : cat.all_books;
  if (totalBooks && moveTo === undefined) {
    const others = state.categories.filter(c => c.category_id !== id)
      .map(c => `${c.category_id}: ${c.category_name}`).join('\n');
    const answer = prompt(t('confirm_del_cat_books', { n: cat.category_name, c: totalBooks }) + '\n\n' + others, '');
    if (!answer) return;
    moveTo = Number(answer.split(/[:\s]/)[0]);
  } else if (!totalBooks && !confirm(t('confirm_del_cat', { n: cat.category_name }))) return;
  await run(() => api('/api/category', 'POST', { action: 'delete', id, move_to: moveTo }));
  loadCategories();
}

async function mergeCategory(id) {
  const cat = state.categories.find(c => c.category_id === id);
  const options = state.categories.filter(c => c.category_id !== id)
    .map(c => `${c.category_id}: ${c.category_name}`).join('\n');
  const answer = prompt(t('merge') + '\n' + options, '');
  if (!answer) return;
  const into = Number(answer.split(/[:\s]/)[0]);
  const target = state.categories.find(c => c.category_id === into);
  if (!target) return toast('?', 'err');
  if (!confirm(t('confirm_merge_cat', { a: cat.category_name, b: target.category_name }))) return;
  await run(() => api('/api/category', 'POST', { action: 'merge', from: id, into }));
  loadCategories();
}

$('#addcat').onclick = async () => {
  const name = $('#newcat').value.trim();
  if (!name) return toast(t('enter_name'), 'err');
  await run(() => api('/api/category', 'POST', { action: 'create', name }));
  $('#newcat').value = '';
  loadCategories();
};

$('#savecatorder').onclick = async () => {
  if (catFilter() !== 'all' || $('#catq').value.trim()) return toast(t('cat_order_filtered'), 'err');
  // 4.11.12: only real categories. The list starts with the «كل الكتب» row, whose data-id is
  // "all"; Number('all') is NaN, JSON turns that into null, and the server answered with
  // «int() argument must be … not 'NoneType'». That row is not a category, so it is dropped.
  const order = [...$('#catlist').querySelectorAll('li')]
    .map(li => String(li.dataset.id || ''))
    .filter(id => id !== '' && id !== 'all')
    .map(id => Number(id))
    .filter(n => Number.isFinite(n));
  if (!order.length) return toast(t('no_rows'), 'err');
  await run(() => api('/api/category', 'POST', { action: 'order', order }));
  catDirty = false;
  $('#catstatus').textContent = t('saved');
  loadCategories();
};

$('#alphacat').onclick = () => {
  if (catFilter() !== 'all' || $('#catq').value.trim()) return toast(t('cat_order_filtered'), 'err');
  const list = $('#catlist');
  // the «كل الكتب» row stays on top; it is not a category and its position is not saved
  const all = list.querySelector('li[data-id="all"]');
  const items = [...list.querySelectorAll('li:not([data-id="all"])')].sort((a, b) =>
    a.querySelector('.nm').textContent.trim().localeCompare(b.querySelector('.nm').textContent.trim(), 'ar'));
  items.forEach(li => list.appendChild(li));
  if (all) list.insertBefore(all, list.firstChild);
  catDirty = true;
  $('#catstatus').textContent = t('save') + '?';
};

/* -------------------------------------------------------------- books */
function booksFilterParams(extra) {
  const params = new URLSearchParams({
    cat: $('#fcat').value,
    q: $('#fq').value.trim(),
    hidden: $('#fhidden').value,
    text: $('#ftext') ? $('#ftext').value : 'all',
    order: $('#forder').value,
  });
  if (state.books.author) params.set('author', String(state.books.author));
  if (extra) for (const [k, v] of Object.entries(extra)) params.set(k, String(v));
  return params;
}

async function loadBooks(offset) {
  const limit = Number(($('#fperpage') && $('#fperpage').value) || state.books.limit || 100);
  const off = Math.max(0, offset || 0);
  const params = booksFilterParams({ limit, offset: off });
  let data = await api('/api/books?' + params.toString());
  if (off > 0 && !data.books.length && data.total > 0) {
    const lastOff = Math.floor((data.total - 1) / limit) * limit;
    data = await api('/api/books?' + booksFilterParams({ limit, offset: lastOff }).toString());
  }
  state.books = {
    rows: data.books, total: data.total, offset: data.offset, limit: data.limit,
    author: state.books.author || null,
  };
  renderBooks();
}

async function selectAllMatchingBooks() {
  const data = await run(() => api('/api/books/ids?' + booksFilterParams().toString()));
  if (!data) return;
  state.selection.clear();
  (data.ids || []).forEach(id => state.selection.add(Number(id)));
  renderBooks();
  toast(t('selected_n_books', { n: state.selection.size }));
}

function renderBooks() {
  const b = state.books;
  $('#booktotal').textContent = `${b.total} ${t('books')}`;
  const body = $('#booktable').querySelector('tbody');
  if (!b.rows.length) {
    body.innerHTML = `<tr><td colspan="7" class="empty">${t('no_rows')}</td></tr>`;
  } else {
    body.innerHTML = b.rows.map(r => `
      <tr data-id="${r.book_id}" class="${state.selection.has(r.book_id) ? 'selected' : ''}${state.book && state.book.book_id === r.book_id ? ' active' : ''}">
        <td class="cb"><input type="checkbox" data-id="${r.book_id}" ${state.selection.has(r.book_id) ? 'checked' : ''}></td>
        <td class="num col-id">${r.book_id}</td>
        <td><span class="bname">${esc(r.book_name)}</span>
          ${r.hidden ? `<span class="badge red">${t('hidden')}</span>` : ''}
          ${r.has_text === false ? `<span class="badge" title="${t('text_missing')}">${t('no_text')}</span>` : ''}</td>
        <td>${esc(r.author_name || '—')}${r.death_text ? ` <span class="small muted">(${esc(r.death_text)})</span>` : ''}</td>
        <td class="col-cat">${esc(r.category_name || '—')}</td>
        <td class="num col-date">${r.book_date == null || r.book_date === 99999 || r.book_date === 0 ? '—' : r.book_date}</td>
        <td class="col-act"><button class="btn small ghost chev" data-open="${r.book_id}"
           title="${t('book_open')}">${LANG === 'ar' ? '‹' : '›'}</button></td>
      </tr>`).join('');
  }
  body.querySelectorAll('input[type=checkbox]').forEach(cb => cb.onchange = () => {
    const id = Number(cb.dataset.id);
    if (cb.checked) state.selection.add(id); else state.selection.delete(id);
    cb.closest('tr').classList.toggle('selected', cb.checked);
    updateBookSelectionUI();
  });
  body.querySelectorAll('tr[data-id]').forEach(tr => tr.onclick = ev => {
    if (ev.target.tagName === 'INPUT' || ev.target.tagName === 'BUTTON') return;
    openBook(Number(tr.dataset.id));
  });
  body.querySelectorAll('button[data-open]').forEach(btn => btn.onclick = () =>
    openBook(Number(btn.dataset.open)));
  const pager = $('#pager');
  pager.style.display = b.total > 0 ? '' : 'none';
  if ($('#prevpage')) $('#prevpage').disabled = b.offset <= 0;
  if ($('#nextpage')) $('#nextpage').disabled = (b.offset + b.limit) >= b.total;
  if ($('#fperpage') && $('#fperpage').value !== String(b.limit)) {
    $('#fperpage').value = String(b.limit);
  }
  $('#pageinfo').textContent = b.total
    ? `${b.offset + 1}–${Math.min(b.offset + b.limit, b.total)} / ${b.total}` : '0';
  updateBookSelectionUI();
}

function updateBookSelectionUI() {
  const b = state.books;
  const checkall = $('#checkall');
  const pageAll = b.rows.length > 0 && b.rows.every(r => state.selection.has(r.book_id));
  const pageSome = b.rows.some(r => state.selection.has(r.book_id));
  if (checkall) {
    checkall.checked = pageAll;
    checkall.indeterminate = !pageAll && pageSome;
  }
  const topBtn = $('#selectallcatbtn');
  if (topBtn) {
    topBtn.disabled = !b.total;
    topBtn.textContent = b.total > 0 ? `${t('select_all_matching')} (${b.total})` : t('select_all_matching');
  }
  const banner = $('#bookselbanner');
  if (banner) {
    if (b.total > b.rows.length && pageAll && state.selection.size < b.total) {
      banner.style.display = '';
      banner.innerHTML = `<span>${esc(t('sel_banner_page', { p: b.rows.length }))}</span>
        <button type="button" class="btn small primary" id="bannerselectall">${esc(t('sel_banner_pick_all', { n: b.total }))}</button>`;
      $('#bannerselectall').onclick = selectAllMatchingBooks;
    } else if (b.total > b.rows.length && state.selection.size >= b.total) {
      banner.style.display = '';
      banner.innerHTML = `<span>${esc(t('sel_banner_all', { n: b.total }))}</span>
        <button type="button" class="btn small ghost" id="bannerclear">${esc(t('bulk_clear'))}</button>`;
      $('#bannerclear').onclick = () => $('#bulkclear').click();
    } else {
      banner.style.display = 'none';
      banner.innerHTML = '';
    }
  }
  updateBulkBar();
}

$('#checkall').onchange = ev => {
  state.books.rows.forEach(r => {
    if (ev.target.checked) state.selection.add(r.book_id); else state.selection.delete(r.book_id);
  });
  renderBooks();
};
if ($('#selectallcatbtn')) $('#selectallcatbtn').onclick = selectAllMatchingBooks;
if ($('#fperpage')) {
  $('#fperpage').value = String(savedBooksLimit);
  $('#fperpage').onchange = () => {
    const val = Math.max(50, Math.min(5000, Number($('#fperpage').value) || 100));
    state.books.limit = val;
    localStorage.setItem(LIMIT_KEY, String(val));
    loadBooks(0);
  };
}
$('#prevpage').onclick = () => loadBooks(Math.max(0, state.books.offset - state.books.limit));
$('#nextpage').onclick = () => loadBooks(state.books.offset + state.books.limit);
$('#searchbtn').onclick = () => { state.books.author = null; loadBooks(0); };
$('#fq').onkeydown = ev => { if (ev.key === 'Enter') { state.books.author = null; loadBooks(0); } };
if ($('#fcat')) $('#fcat').onchange = () => { state.books.author = null; loadBooks(0); };
if ($('#fhidden')) $('#fhidden').onchange = () => loadBooks(0);
if ($('#forder')) $('#forder').onchange = () => loadBooks(0);
/* 4.11.14: «في المكتبة فقط» belongs to the whole screen, not to the books column alone */
if ($('#ftext')) $('#ftext').onchange = async () => { await loadCategories(); await loadBooks(0); };

function updateBulkBar() {
  const n = state.selection.size;
  $('#bulkbar').style.display = n ? '' : 'none';
  if (!n) closeBulkCatMenu();
  $('#selcount').textContent = `${n} ${t('selected')}`;
  const btn = $('#bulkselectall');
  if (btn) {
    const total = state.books.total || 0;
    if (n > 0 && total > n) {
      btn.style.display = '';
      btn.textContent = t('select_all_count', { n: total });
      btn.onclick = selectAllMatchingBooks;
    } else {
      btn.style.display = 'none';
    }
  }
}
$('#bulkclear').onclick = () => { state.selection.clear(); renderBooks();
  const p = $('#bulkauthorpanel'); if (p) p.style.display = 'none'; };

async function bulk(op, extra) {
  const ids = [...state.selection];
  if (!ids.length) return toast(t('need_sel'), 'err');
  const res = await run(() => api('/api/books/bulk', 'POST', Object.assign({ ids, op }, extra || {})));
  return res;
}

/* ---- searchable + scrollable bulk category combobox ---- */
let bulkCatDirty = false;
let bulkCatIdx = 0;
let bulkCatFiltered = [];

function normArSearch(s) {
  return String(s || '')
    .replace(/[\u064B-\u065F\u0670\u0640]/g, '')
    .replace(/[أإآٱ]/g, 'ا')
    .replace(/ى/g, 'ي')
    .replace(/ة/g, 'ه')
    .replace(/ؤ/g, 'و')
    .replace(/ئ/g, 'ي')
    .toLowerCase()
    .trim();
}

function bulkCatSource() {
  return (state.catFilter && state.catFilter !== 'all' && state.categoriesAll)
    ? state.categoriesAll : (state.categories || []);
}

function syncBulkCatDisplay() {
  const inp = $('#bulkcatinput');
  const sel = $('#bulkcat');
  if (!inp || !sel) return;
  const src = bulkCatSource();
  if (!sel.value && src.length) sel.value = String(src[0].category_id);
  const hit = src.find(c => String(c.category_id) === String(sel.value));
  inp.value = hit ? `${hit.category_name} (${hit.books})` : '';
  bulkCatDirty = false;
}

function closeBulkCatMenu() {
  const menu = $('#bulkcatmenu');
  const btn = $('#bulkcatbtn');
  if (menu) menu.style.display = 'none';
  if (btn) btn.setAttribute('aria-expanded', 'false');
}

function positionBulkCatMenu() {
  const combo = $('#bulkcatcombo');
  const menu = $('#bulkcatmenu');
  if (!combo || !menu) return;
  const r = combo.getBoundingClientRect();
  const menuW = Math.max(250, Math.min(360, r.width + 40));
  const estH = Math.min(290, menu.scrollHeight || 260);
  const spaceAbove = r.top - 8;
  const spaceBelow = window.innerHeight - r.bottom - 8;
  menu.style.width = menuW + 'px';
  const left = Math.max(8, Math.min(window.innerWidth - menuW - 8,
    LANG === 'ar' ? (r.right - menuW) : r.left));
  menu.style.left = left + 'px';
  if (spaceAbove >= estH || spaceAbove >= spaceBelow) {
    const maxH = Math.max(140, Math.min(290, spaceAbove));
    menu.style.maxHeight = maxH + 'px';
    menu.style.top = 'auto';
    menu.style.bottom = (window.innerHeight - r.top + 4) + 'px';
  } else {
    const maxH = Math.max(140, Math.min(290, spaceBelow));
    menu.style.maxHeight = maxH + 'px';
    menu.style.bottom = 'auto';
    menu.style.top = (r.bottom + 4) + 'px';
  }
}

function pickBulkCat(cat) {
  if (!cat) return;
  $('#bulkcat').value = String(cat.category_id);
  $('#bulkcatinput').value = `${cat.category_name} (${cat.books})`;
  bulkCatDirty = false;
  closeBulkCatMenu();
}

function renderBulkCatMenu(filterStr) {
  const menu = $('#bulkcatmenu');
  const sel = $('#bulkcat');
  if (!menu) return;
  const src = bulkCatSource();
  const q = normArSearch(filterStr);
  bulkCatFiltered = q
    ? src.filter(c => normArSearch(c.category_name).includes(q) || String(c.category_id) === q)
    : src.slice();
  if (!bulkCatFiltered.length) {
    menu.innerHTML = `<div class="catcombo-empty">${esc(t('no_rows'))}</div>`;
    bulkCatIdx = -1;
  } else {
    if (bulkCatIdx < 0 || bulkCatIdx >= bulkCatFiltered.length) bulkCatIdx = 0;
    if (!q) {
      const selIdx = bulkCatFiltered.findIndex(c => String(c.category_id) === String(sel.value));
      if (selIdx >= 0) bulkCatIdx = selIdx;
    }
    menu.innerHTML = bulkCatFiltered.map((c, i) => `
      <button type="button" class="catcombo-item${i === bulkCatIdx ? ' active' : ''}${String(c.category_id) === String(sel.value) ? ' selected' : ''}" data-cid="${c.category_id}" data-idx="${i}">
        <span class="nm">${esc(c.category_name)}</span>
        <span class="cnt">${c.books}</span>
      </button>`).join('');
    menu.querySelectorAll('.catcombo-item').forEach(btn => {
      btn.onmousedown = ev => {
        ev.preventDefault();
        const cat = bulkCatFiltered[Number(btn.dataset.idx)];
        pickBulkCat(cat);
      };
    });
  }
  menu.style.display = '';
  if ($('#bulkcatbtn')) $('#bulkcatbtn').setAttribute('aria-expanded', 'true');
  positionBulkCatMenu();
  const activeEl = menu.querySelector('.catcombo-item.active');
  if (activeEl) activeEl.scrollIntoView({ block: 'nearest' });
}

if ($('#bulkcatinput')) {
  $('#bulkcatinput').addEventListener('focus', () => {
    $('#bulkcatinput').select();
    bulkCatIdx = -1;
    renderBulkCatMenu('');
  });
  $('#bulkcatinput').addEventListener('input', () => {
    bulkCatDirty = true;
    bulkCatIdx = 0;
    renderBulkCatMenu($('#bulkcatinput').value);
  });
  $('#bulkcatinput').addEventListener('keydown', ev => {
    const menu = $('#bulkcatmenu');
    const open = menu && menu.style.display !== 'none';
    if (ev.key === 'ArrowDown') {
      ev.preventDefault();
      if (!open) renderBulkCatMenu(bulkCatDirty ? $('#bulkcatinput').value : '');
      else if (bulkCatFiltered.length) {
        bulkCatIdx = (bulkCatIdx + 1) % bulkCatFiltered.length;
        renderBulkCatMenu(bulkCatDirty ? $('#bulkcatinput').value : '');
      }
    } else if (ev.key === 'ArrowUp') {
      ev.preventDefault();
      if (!open) renderBulkCatMenu(bulkCatDirty ? $('#bulkcatinput').value : '');
      else if (bulkCatFiltered.length) {
        bulkCatIdx = (bulkCatIdx - 1 + bulkCatFiltered.length) % bulkCatFiltered.length;
        renderBulkCatMenu(bulkCatDirty ? $('#bulkcatinput').value : '');
      }
    } else if (ev.key === 'Enter' && open) {
      ev.preventDefault();
      if (bulkCatIdx >= 0 && bulkCatFiltered[bulkCatIdx]) pickBulkCat(bulkCatFiltered[bulkCatIdx]);
    } else if (ev.key === 'Escape' && open) {
      ev.preventDefault();
      syncBulkCatDisplay();
      closeBulkCatMenu();
    }
  });
}
if ($('#bulkcatbtn')) {
  $('#bulkcatbtn').onclick = ev => {
    ev.stopPropagation();
    const menu = $('#bulkcatmenu');
    if (menu && menu.style.display !== 'none') {
      syncBulkCatDisplay();
      closeBulkCatMenu();
    } else {
      bulkCatDirty = false;
      bulkCatIdx = -1;
      renderBulkCatMenu('');
      if ($('#bulkcatinput')) $('#bulkcatinput').focus();
    }
  };
}
document.addEventListener('mousedown', ev => {
  const menu = $('#bulkcatmenu');
  const combo = $('#bulkcatcombo');
  if (!menu || menu.style.display === 'none') return;
  if (!menu.contains(ev.target) && (!combo || !combo.contains(ev.target))) {
    syncBulkCatDisplay();
    closeBulkCatMenu();
  }
});

function resolveBulkCat() {
  if (bulkCatDirty) {
    const q = normArSearch($('#bulkcatinput').value);
    const src = bulkCatSource();
    const exact = src.find(c => normArSearch(c.category_name) === q || String(c.category_id) === q);
    const matches = src.filter(c => normArSearch(c.category_name).includes(q));
    const chosen = exact || (matches.length === 1 ? matches[0] : null);
    if (!chosen) {
      toast(t('ph_cat_pick'), 'err');
      return null;
    }
    pickBulkCat(chosen);
  }
  const cid = Number($('#bulkcat').value);
  return Number.isFinite(cid) && $('#bulkcat').value !== '' ? cid : null;
}

$('#bulkmove').onclick = async () => {
  const category = resolveBulkCat();
  if (category == null) return;
  await bulk('move', { category });
  loadBooks(state.books.offset); loadCategories();
};
/* ---- 4.4: pick an existing author instead of typing the name exactly ---- */
state.bulkAuthor = null;
state.authorHints = [];

async function authorChoices(q) {
  const params = new URLSearchParams({ limit: q ? 40 : 200 });
  if (q) params.set('q', q); else params.set('order', 'books');
  const res = await api('/api/authors?' + params.toString());
  return res.authors || [];
}

async function refreshAuthorHints() {
  const q = $('#bulkauthor').value.trim();
  const list = await authorChoices(q);
  state.authorHints = list;
  const dl = $('#authorhints');
  if (dl) dl.innerHTML = list.map(a => `<option value="${esc(a.author_name)}"></option>`).join('');
  return list;
}

$('#bulkauthor').addEventListener('focus', refreshAuthorHints);
let hintTimer = null;
$('#bulkauthor').addEventListener('input', () => {
  state.bulkAuthor = null;
  $('#bulkauthorstate').textContent = '';
  clearTimeout(hintTimer);
  hintTimer = setTimeout(refreshAuthorHints, 250);
});
$('#bulkauthor').addEventListener('change', () => {         // fires on a datalist pick
  const name = $('#bulkauthor').value.trim().toLowerCase();
  const hit = (state.authorHints || []).find(a => (a.author_name || '').toLowerCase() === name);
  if (hit) pickAuthor(hit);
});

function pickAuthor(author) {
  state.bulkAuthor = author;
  $('#bulkauthor').value = author.author_name;
  $('#bulkauthorstate').textContent =
    t('picked_author', { n: author.author_name, id: author.author_id });
  $('#bulkauthorpanel').style.display = 'none';
}

$('#bulkauthorpick').onclick = async () => {
  const panel = $('#bulkauthorpanel');
  if (panel.style.display !== 'none') { panel.style.display = 'none'; return; }
  const q = $('#bulkauthor').value.trim();
  const list = await run(() => authorChoices(q));
  if (!list) return;
  state.authorHints = list;
  panel.innerHTML = list.length
    ? list.map(a => `<button class="btn small" data-aid="${a.author_id}">
         ${esc(a.author_name)}${a.death_text ? ` <span class="small muted">(${esc(a.death_text)})</span>` : ''}
         <span class="small muted">· ${a.books}</span></button>`).join('')
    : `<span class="small muted">${t('no_rows')}</span>`;
  panel.style.display = '';
  panel.querySelectorAll('button[data-aid]').forEach(btn => btn.onclick = () => {
    const hit = list.find(a => String(a.author_id) === btn.dataset.aid);
    if (hit) pickAuthor(hit);
  });
};

$('#bulkauthorbtn').onclick = async () => {
  const name = $('#bulkauthor').value.trim();
  const picked = state.bulkAuthor;
  if (!name && !picked) return toast(t('enter_name'), 'err');
  const extra = picked && (!name || picked.author_name === name)
    ? { author_id: picked.author_id }                      // an existing author, by id
    : { new_author_name: name,                             // typed: reuse by name or create
        new_author_death_text: $('#bulkdeath').value.trim() || null };
  const res = await bulk('author', extra);
  const r = res && res.result;
  if (r) {
    if (r.created) toast(t('author_created', { n: r.author_name, id: r.authors }), 'ok');
    else toast(t('author_reused', { n: r.author_name, id: r.authors }), 'ok');
    if (r.death_label) toast(t('death_set', { d: r.death_label }));
    if (r.similar && r.similar.length) {
      toast(t('similar_authors') + ' ' + r.similar.map(a => `${a.author_name} (${a.author_id})`).join(' · '), 'err');
    }
  }
  state.bulkAuthor = null;
  $('#bulkauthor').value = '';
  $('#bulkauthorstate').textContent = '';
  $('#bulkauthorpanel').style.display = 'none';
  loadBooks(state.books.offset); loadCategories();
};
/* ---- 4.5: merge the selected books into one book, each source a heading ---- */
state.merge = { ids: [], info: null, author: null };

function mergeOpen() {
  const ids = [...state.selection];
  if (ids.length < 2) return toast(t('merge_need_two'), 'err');
  state.merge = { ids, info: null, author: null };
  const first = state.books.rows.find(r => r.book_id === ids[0]) || {};
  $('#mergename').value = `${first.book_name || ''} (مجموع ${ids.length} كتب)`.trim();
  $('#mergeauthor').value = first.author_name || '';
  $('#mergeauthorstate').textContent = '';
  $('#mergedate').value = first.book_date == null ? '' : first.book_date;
  const cats = state.categories || [];
  const cat = first.book_category != null ? first.book_category : (cats[0] && cats[0].category_id);
  $('#mergecat').innerHTML = cats.map(c =>
    `<option value="${c.category_id}"${Number(c.category_id) === Number(cat) ? ' selected' : ''}>${esc(c.category_name)}</option>`).join('');
  $('#mergeparts').checked = false;
  document.querySelectorAll('input[name="mergesrc"]').forEach(r => { r.checked = r.value === 'keep'; });
  $('#mergeauthorpanel').style.display = 'none';
  $('#mergecounts').textContent = t('merge_working');
  $('#mergecounts').classList.remove('err');
  $('#mergedlg').style.display = '';
  mergeRender();
  mergePreview();
}

function mergeClose() { $('#mergedlg').style.display = 'none'; }

function mergeRender() {
  const info = state.merge.info;
  const rows = info ? info.books.filter(b => state.merge.ids.includes(b.id)) : [];
  $('#mergelist').innerHTML = [
    `<div class="small muted">${esc(t('merge_order'))}</div>`,
    ...state.merge.ids.map((id, i) => {
      const book = rows.find(b => b.id === id) || {};
      const pages = book.pages == null ? '' : (book.pages ? `${book.pages} ${t('pages')}` : t('merge_no_text'));
      return `<div class="row">
        <span class="n">${i + 1}</span>
        <span class="nm">${esc(book.name || ('#' + id))}</span>
        <span class="pg">${esc(pages)}</span>
        <button class="btn small ghost iconbtn" data-mv="-1" data-id="${id}" ${i === 0 ? 'disabled' : ''}>↑</button>
        <button class="btn small ghost iconbtn" data-mv="1" data-id="${id}" ${i === state.merge.ids.length - 1 ? 'disabled' : ''}>↓</button>
        <button class="btn small ghost iconbtn" data-rm="${id}" title="${esc(t('merge_remove'))}">✕</button>
      </div>`;
    })
  ].join('');
  $('#mergelist').querySelectorAll('[data-mv]').forEach(btn => btn.onclick = () => {
    const id = Number(btn.dataset.id), step = Number(btn.dataset.mv);
    const at = state.merge.ids.indexOf(id);
    const to = at + step;
    if (to < 0 || to >= state.merge.ids.length) return;
    state.merge.ids.splice(to, 0, state.merge.ids.splice(at, 1)[0]);
    mergeRender();
    mergePreview();
  });
  $('#mergelist').querySelectorAll('[data-rm]').forEach(btn => btn.onclick = () => {
    const id = Number(btn.dataset.rm);
    state.merge.ids = state.merge.ids.filter(x => x !== id);
    if (state.merge.ids.length < 2) { toast(t('merge_need_two'), 'err'); return mergeClose(); }
    mergeRender();
    mergePreview();
  });
}

async function mergePreview() {
  if (state.merge.ids.length < 2) return;
  const res = await run(() => api('/api/books/merge/preview', 'POST', { ids: state.merge.ids }), true);
  const info = res && res.result;
  if (!info) { $('#mergecounts').textContent = t('merge_need_java'); $('#mergecounts').classList.add('err'); return; }
  state.merge.info = info;
  const box = $('#mergecounts');
  box.classList.remove('err');
  box.textContent = t('merge_counts', { b: info.books.length, p: info.pages,
                                        t: info.titles, h: info.headings });
  if (info.empty && info.empty.length) {
    box.classList.add('err');
    box.textContent += ' — ' + t('merge_empty', { ids: info.empty.join('، ') });
  }
  mergeRender();
}

$('#bulkmerge').onclick = mergeOpen;
$('#mergex').onclick = mergeClose;
$('#mergecancel').onclick = mergeClose;
$('#mergepreview').onclick = mergePreview;

let mergeHintTimer = null;
$('#mergeauthor').addEventListener('focus', mergeAuthorHints);
$('#mergeauthor').addEventListener('input', () => {
  state.merge.author = null;
  $('#mergeauthorstate').textContent = '';
  clearTimeout(mergeHintTimer);
  mergeHintTimer = setTimeout(mergeAuthorHints, 250);
});
async function mergeAuthorHints() {
  if (!$('#mergedlg') || $('#mergedlg').style.display === 'none') return;
  const q = $('#mergeauthor').value.trim();
  const list = await run(() => authorChoices(q), true);
  if (!list) return;
  state.authorHints = list;
  const dl = $('#authorhints');
  if (dl) dl.innerHTML = list.map(a => `<option value="${esc(a.author_name)}"></option>`).join('');
}
$('#mergeauthor').addEventListener('change', () => {
  const name = $('#mergeauthor').value.trim().toLowerCase();
  const hit = (state.authorHints || []).find(a => (a.author_name || '').toLowerCase() === name);
  state.merge.author = hit || null;
  $('#mergeauthorstate').textContent = hit
    ? t('picked_author', { n: hit.author_name, id: hit.author_id }) : '';
});
$('#mergeauthorpick').onclick = async () => {
  const panel = $('#mergeauthorpanel');
  if (panel.style.display !== 'none') { panel.style.display = 'none'; return; }
  const list = await run(() => authorChoices($('#mergeauthor').value.trim()));
  if (!list) return;
  state.authorHints = list;
  panel.innerHTML = list.length
    ? list.map(a => `<button class="btn small" data-aid="${a.author_id}">
         ${esc(a.author_name)}${a.death_text ? ` <span class="small muted">(${esc(a.death_text)})</span>` : ''}
         <span class="small muted">· ${a.books}</span></button>`).join('')
    : `<span class="small muted">${t('no_rows')}</span>`;
  panel.style.display = '';
  panel.querySelectorAll('button[data-aid]').forEach(btn => btn.onclick = () => {
    const hit = list.find(a => String(a.author_id) === btn.dataset.aid);
    if (!hit) return;
    state.merge.author = hit;
    $('#mergeauthor').value = hit.author_name;
    $('#mergeauthorstate').textContent = t('picked_author', { n: hit.author_name, id: hit.author_id });
    panel.style.display = 'none';
  });
};

$('#mergedlg').addEventListener('click', ev => {
  if (ev.target && ev.target.id === 'mergedlg') mergeClose();
});
document.addEventListener('keydown', ev => {
  const dlg = $('#mergedlg');
  if (dlg && dlg.style.display !== 'none' && ev.key === 'Escape') mergeClose();
});

$('#mergerun').onclick = async () => {
  const ids = [...state.merge.ids];
  if (ids.length < 2) return toast(t('merge_need_two'), 'err');
  const name = $('#mergename').value.trim();
  const author = state.merge.author;
  const chosen = document.querySelector('input[name="mergesrc"]:checked');
  const sources = chosen ? chosen.value : 'keep';
  const info = state.merge.info || {};
  const planned = info.new_id || '?';
  if (!confirm(t('merge_confirm', { b: ids.length, n: name || '—', id: planned }))) return;
  if (sources === 'delete' && !confirm(t('merge_confirm_delete'))) return;
  $('#mergecounts').textContent = t('merge_working');
  const body = {
    ids,
    name: name || null,
    parts: $('#mergeparts').checked,
    sources,
    category: Number($('#mergecat').value),
    date: $('#mergedate').value.trim() || null,
    author_id: author ? author.author_id : null,
    author_name: $('#mergeauthor').value.trim() || null
  };
  const res = await run(() => api('/api/books/merge', 'POST', body), true);
  const r = res && res.result;
  if (!r) { $('#mergecounts').textContent = t('merge_need_java'); return; }
  mergeClose();
  toast(t('merge_done', { id: r.id, n: r.name, p: r.pages, t: r.titles }), 'ok');
  toast(r.checked ? t('merge_check_ok', { p: r.written_pages })
                  : t('merge_check_bad', { p: r.written_pages, e: r.pages }),
        r.checked ? '' : 'err');
  if (r.sources === 'hide') toast(t('merge_sources_hidden', { c: r.hidden }));
  if (r.sources === 'delete') toast(t('merge_sources_deleted', { c: r.deleted.length }));
  if (r.skipped && r.skipped.length) {
    toast(t('merge_empty', { ids: r.skipped.map(s => s.id).join('، ') }), 'err');
  }
  state.selection.clear();
  updateBulkBar();
  loadBooks(0);
  loadCategories();
  oldReconcileIfLoaded({ check_all: true });
  trReconcileIfLoaded({ check_all: true });
};

$('#bulkhide').onclick = async () => { await bulk('hide', { hidden: true }); loadBooks(state.books.offset); };
$('#bulkunhide').onclick = async () => { await bulk('hide', { hidden: false }); loadBooks(state.books.offset); };
$('#bulkappend').onclick = async () => {
  const category = resolveBulkCat();
  if (category == null) return;
  await bulk('append_order', { category });
  loadBooks(state.books.offset);
};
$('#bulkindex').onclick = async () => {
  const ids = [...state.selection];
  const r = await run(() => api('/api/index/refresh', 'POST', { ids }));
  const idx = (r && r.index) || {};
  toast(idx.ok ? t('index_done', { c: idx.done })
               : t('index_off') + ' — ' + (idx.detail || idx.reason || ''), idx.ok ? 'ok' : 'err');
};

$('#bulkdelete').onclick = async () => {
  const ids = [...state.selection];
  if (!ids.length) return toast(t('need_sel'), 'err');
  const msg = t('confirm_delete_books').replace('{c}', ids.length) + '\n' + ids.slice(0, 12).join(', ')
    + (ids.length > 12 ? ' …' : '');
  if (!confirm(msg)) return;
  const r = await run(() => api('/api/books/delete', 'POST', { ids }));
  if (r) toast(t('deleted_books', { c: r.result.removed }), 'ok');
  state.selection.clear();
  loadBooks(0); loadCategories();
  oldReconcileIfLoaded({ afterDelete: true, check_all: true });
  trReconcileIfLoaded({ afterDelete: true, check_all: true });
};

/* -------------------------------------------------------- book drawer */
async function openBook(id) {
  const data = await api('/api/book/' + id);
  state.book = data;
  $('#dtitle').textContent = data.book_name;
  const cats = data.categories.map(c =>
    `<option value="${c.category_id}" ${c.category_id === data.book_category ? 'selected' : ''}>
       ${esc(c.category_name)}</option>`).join('');
  $('#dbody').innerHTML = `
    <section class="cardsec">
      <h4>${t('sec_main')}</h4>
      <label class="field"><span>${t('name')}</span>
        <input type="text" id="f_name" value="${esc(data.book_name)}"></label>
      <div class="grid2">
        <label class="field"><span>${t('category')}</span>
          <select id="f_cat">${cats}</select></label>
        <label class="field"><span>${t('new_cat')}</span>
          <input type="text" id="f_newcat" placeholder="${t('new_cat_name')}"></label>
      </div>
    </section>

    <section class="cardsec">
      <h4>${t('sec_author')}</h4>
      <label class="field"><span>${t('author')} <span class="muted">(id ${data.main_author ?? '—'})</span></span>
        <input type="text" id="f_author" value="${esc(data.author_name || '')}"></label>
      <label class="field"><span>${t('death')}</span>
        <input type="text" id="f_author_death" list="deathhints"
               value="${esc(data.death_text ?? (data.death_number === 99999 ? '' : (data.death_number ?? '')))}"
               placeholder="${t('death_hint')}"></label>
      <div class="row">
        <button class="btn small" id="findauthor">${t('pick_author')}</button>
        <span class="small muted" id="authorstate"></span>
      </div>
    </section>

    <section class="cardsec">
      <h4>${t('sec_publish')}</h4>
      <div class="grid2">
        <label class="field"><span>${t('date')}</span>
          <input type="number" id="f_date" value="${data.book_date ?? ''}">
          <span class="small muted">${t('true_date')}: ${data.true_date ?? '—'}</span></label>
        <label class="field"><span>${t('printed')}</span>
          <select id="f_printed">
            ${[['', ''], [1, '1'], [2, '2'], [3, '3']].map(([v, l]) =>
              `<option value="${v}" ${String(data.printed ?? '') === String(v) ? 'selected' : ''}>${l}</option>`).join('')}
          </select></label>
      </div>
      <label class="checkline" style="margin-top:8px">
        <input type="checkbox" id="f_hidden" ${data.hidden ? 'checked' : ''}> ${t('hidden')}</label>
      <div class="kv">
        <dt>${t('pages')}</dt><dd>${data.pages ?? '—'}</dd>
        <dt>${t('titles')}</dt><dd>${data.titles ?? '—'}</dd>
        <dt>${t('file')}</dt><dd class="mono">${esc(data.structure_file)} ${data.structure_exists ? '✓' : t('missing')}</dd>
      </div>
    </section>

    <section class="cardsec">
      <h4>${t('sec_meta')} <span class="muted small">meta_data</span></h4>
      <textarea id="f_meta" spellcheck="false" rows="3">${esc(data.meta_data || '')}</textarea>
      <span class="small muted">{"date":"DDMMYYYY", "group":…, "sub_books":…}</span>
    </section>

    <section class="cardsec">
      <h4>${t('sec_betaka')} <span class="muted small">${t('betaka')}</span></h4>
      <p class="small muted">${data.betaka_available ? t('betaka_note') : t('betaka_need_java')}</p>
      <textarea id="f_betaka" spellcheck="false" rows="5" ${data.betaka_available ? '' : 'disabled'}>${esc(data.betaka || '')}</textarea>
    </section>`;

  let authorId = data.main_author;
  data._pickedAuthorId = data.main_author;
  data._pickedAuthorName = data.author_name || '';
  $('#findauthor').onclick = async () => {
    const q = $('#f_author').value.trim();
    const res = await api('/api/authors?q=' + encodeURIComponent(q) + '&limit=12');
    const box = $('#authorstate');
    if (!res.authors.length) {
      box.innerHTML = `<span class="small">${t('no_rows')} — </span>
        <button class="btn small" id="mkAuthor">${t('create_author')}</button>`;
      $('#mkAuthor').onclick = async () => {
        const name = q || prompt(t('enter_name'), '');
        if (!name) return;
        const r = await api('/api/author', 'POST',
          { action: 'create', name, death: $('#f_author_death').value || null });
        authorId = r.result.id;
        data._pickedAuthorId = authorId;
        data._pickedAuthorName = name;
        $('#f_author').value = name;
        $('#authorstate').textContent = t('author_created', { n: name, id: authorId });
      };
      return;
    }
    box.innerHTML = res.authors.map(a =>
      `<button class="btn small" data-aid="${a.author_id}" data-aname="${esc(a.author_name)}">${esc(a.author_name)}
        ${a.death_text ? '(' + esc(a.death_text) + ')' : ''} · ${a.books}</button>`).join(' ');
    box.querySelectorAll('button[data-aid]').forEach(btn => btn.onclick = () => {
      authorId = Number(btn.dataset.aid);
      const pickedName = btn.dataset.aname || '';
      data._pickedAuthorId = authorId;
      data._pickedAuthorName = pickedName;
      $('#f_author').value = pickedName;
      $('#authorstate').textContent = 'id ' + authorId;
    });
  };
  showCard(true);
}

function showCard(open) {
  const drawer = $('#drawer');
  if (!drawer) return;
  drawer.classList.toggle('hidden', !open);
  const pane = drawer.closest('.pane');
  if (pane) pane.classList.toggle('open', open);
  // with no book open the third panel is not there at all: the books get the room
  const view = document.getElementById('tab-library');
  if (view) view.classList.toggle('card-open', !!open);
  const id = open && state.book ? state.book.book_id : null;
  document.querySelectorAll('#booktable tbody tr').forEach(tr =>
    tr.classList.toggle('active', Number(tr.dataset.id) === id));
}

$('#dclose').onclick = $('#dcancel').onclick = () => { showCard(false); state.book = null; };

$('#dsave').onclick = async () => {
  const data = state.book;
  if (!data) return;
  const payload = {
    id: data.book_id,
    name: $('#f_name').value.trim(),
    category: $('#f_cat').value || null,
    date: $('#f_date').value,
    hidden: $('#f_hidden').checked,
    printed: $('#f_printed').value,
    meta_data: $('#f_meta').value.trim()
  };
  if ($('#f_newcat').value.trim()) payload.new_category_name = $('#f_newcat').value.trim();
  const authorName = $('#f_author').value.trim();
  if (data._pickedAuthorId && authorName && authorName === (data._pickedAuthorName || '')
      && data._pickedAuthorId !== data.main_author) {
    payload.author_id = data._pickedAuthorId;
  } else if (authorName && authorName !== (data.author_name || '')) {
    // resolve by name: reuse an existing author or create one
    const res = await run(() => api('/api/authors?q=' + encodeURIComponent(authorName) + '&limit=20'));
    if (!res) return;
    const exact = res.authors.find(a => a.author_name === authorName);
    if (exact) payload.author_id = exact.author_id;
    else {
      const r = await run(() => api('/api/author', 'POST',
        { action: 'create', name: authorName, death: $('#f_author_death').value || null }));
      if (!r) return;
      payload.author_id = r.result.id;
      if (r.result.similar && r.result.similar.length) {
        toast(t('similar_authors') + ' ' + r.result.similar.map(a => a.author_name).join(' · '), 'err');
      }
    }
  } else if (data.main_author) {
    const typed = $('#f_author_death').value.trim();
    const shown = (data.death_text ?? (data.death_number === 99999 ? '' : String(data.death_number ?? ''))).trim();
    if (typed !== shown) {
      const upd = { action: 'update', id: data.main_author, death: typed };
      if (typed === (data.death_text ?? '').trim()) upd.death_number = data.death_number;
      await run(() => api('/api/author', 'POST', upd));
    }
  }
  if (payload.meta_data) { try { JSON.parse(payload.meta_data); } catch (e) { return toast('meta_data: JSON', 'err'); } }
  await run(() => api('/api/book', 'POST', payload));
  if ($('#f_betaka').value !== (data.betaka || '') && !$('#f_betaka').disabled) {
    const r = await run(() => api('/api/book/betaka', 'POST',
      { id: data.book_id, text: $('#f_betaka').value }), true);
    if (r && r.index && r.index.ok === false) toast(t('index_off'), 'err');
  }
  showCard(false);
  state.book = null;
  loadBooks(state.books.offset);
  loadCategories();
};

/* ------------------------------------------------------------ authors */
let authorOffset = 0;

function formatAuthorDeath(a) {
  if (!a) return '—';
  if (a.death_text) return String(a.death_text);
  if (a.death_number != null && Number(a.death_number) < 99999) return String(a.death_number);
  return t('auth_death_unknown');
}

function renderAuthorList() {
  const ul = $('#authlist');
  if (!ul) return;
  const rows = state.authors.rows || [];
  if (!rows.length) {
    ul.innerHTML = `<li class="empty small muted">${esc(t('no_rows'))}</li>`;
    return;
  }
  const sel = state.authors.selectedId;
  ul.innerHTML = rows.map(a => `
    <li data-aid="${a.author_id}" class="${Number(a.author_id) === Number(sel) ? 'active' : ''}">
      <span class="nm" title="${esc(a.author_name)}">${esc(a.author_name)}</span>
      <span class="authdeath">${esc(formatAuthorDeath(a))}</span>
      <span class="au">${a.books ?? 0}</span>
    </li>`).join('');
  ul.querySelectorAll('li[data-aid]').forEach(li => {
    li.onclick = () => selectAuthor(Number(li.dataset.aid));
  });
  const active = ul.querySelector('li.active');
  if (active) active.scrollIntoView({ block: 'nearest' });
}

function renderAuthorPager() {
  const box = $('#authpager');
  if (!box) return;
  const total = state.authors.total || 0;
  const limit = state.authors.limit || 200;
  const offset = state.authors.offset || 0;
  if (total <= limit) {
    box.innerHTML = '';
    box.style.display = 'none';
    return;
  }
  box.style.display = '';
  const from = offset + 1;
  const to = Math.min(offset + (state.authors.rows || []).length, total);
  box.innerHTML = `
    <button class="btn small" id="aprev" ${offset <= 0 ? 'disabled' : ''}>${t('prev')}</button>
    <span class="small muted">${from}–${to} / ${total}</span>
    <button class="btn small" id="anext" ${to >= total ? 'disabled' : ''}>${t('next')}</button>`;
  const prev = $('#aprev');
  const next = $('#anext');
  if (prev) prev.onclick = () => loadAuthors(Math.max(0, offset - limit), true);
  if (next) next.onclick = () => loadAuthors(offset + limit, true);
}

async function loadAuthors(offset, preserveSelected) {
  authorOffset = offset || 0;
  state.authors.offset = authorOffset;
  const params = new URLSearchParams({
    q: $('#aq').value.trim(),
    order: state.authors.order || 'alpha',
    limit: state.authors.limit || 200,
    offset: authorOffset,
    empty: $('#aempty').checked ? '1' : '0'
  });
  const data = await api('/api/authors?' + params.toString());
  state.authors.rows = data.authors || [];
  state.authors.total = data.total || 0;
  $('#atotal').textContent = `${state.authors.total} ${t('authors')}`;
  if (!params.get('q') && !$('#aempty').checked && $('#c_auth')) {
    $('#c_auth').textContent = data.total;
  }
  document.querySelectorAll('#authsort button[data-asort]').forEach(btn => {
    btn.classList.toggle('active', btn.dataset.asort === (state.authors.order || 'alpha'));
  });
  if (!preserveSelected && state.authors.selectedId == null && state.authors.rows.length) {
    state.authors.selectedId = state.authors.rows[0].author_id;
  }
  renderAuthorList();
  renderAuthorPager();
  if (state.authors.selectedId != null) {
    await loadAuthorDetail(state.authors.selectedId, true);
  } else {
    showAuthorEmpty();
  }
}

function showAuthorEmpty() {
  state.authors.detail = null;
  if ($('#authempty')) $('#authempty').style.display = '';
  if ($('#authdetail')) $('#authdetail').style.display = 'none';
}

async function selectAuthor(aid) {
  if (state.authors.selectedId !== aid) {
    state.authors.bookSel.clear();
  }
  state.authors.selectedId = aid;
  renderAuthorList();
  await loadAuthorDetail(aid, false);
}

async function loadAuthorDetail(aid, keepSel) {
  if (!aid) return showAuthorEmpty();
  let data;
  try {
    data = await api('/api/author/' + aid);
  } catch (err) {
    state.authors.selectedId = null;
    showAuthorEmpty();
    return;
  }
  if (state.authors.selectedId !== aid) return;
  state.authors.detail = data;
  const a = data.author;
  if (!keepSel) state.authors.bookSel.clear();
  else {
    const valid = new Set((data.books || []).map(b => b.book_id));
    for (const id of [...state.authors.bookSel]) {
      if (!valid.has(id)) state.authors.bookSel.delete(id);
    }
  }
  $('#authempty').style.display = 'none';
  $('#authdetail').style.display = '';

  $('#authdname').textContent = a.author_name || '—';
  $('#authdid').textContent = '#' + a.author_id;
  $('#authdbooks').textContent = `${data.total} ${t('books')}`;
  $('#authddeathbadge').textContent = formatAuthorDeath(a);

  const nameIn = $('#autheditname');
  const deathIn = $('#autheditdeath');
  nameIn.value = a.author_name || '';
  deathIn.value = a.death_text ?? (a.death_number != null && a.death_number < 99999 ? String(a.death_number) : '');
  deathIn.dataset.origText = a.death_text ?? '';
  deathIn.dataset.origNumber = a.death_number != null ? String(a.death_number) : '';
  $('#autheditdeathnum').textContent =
    a.death_number != null ? t('auth_num_sort', { n: a.death_number }) : '';
  $('#authdelbtn').disabled = (data.total || 0) > 0;
  $('#authdelbtn').title = (data.total || 0) > 0 ? t('auth_empty_books') : '';

  renderAuthorBooks();
  loadAuthorBio(aid);
}

async function loadAuthorBio(aid) {
  const bioEl = $('#authbio');
  const stateEl = $('#authbiostate');
  const saveBtn = $('#authbiosave');
  const msgEl = $('#authbiomsg');
  if (!bioEl || !stateEl) return;
  state.authors.card = null;
  bioEl.value = '';
  bioEl.disabled = true;
  if (saveBtn) saveBtn.disabled = true;
  if (msgEl) msgEl.textContent = '';
  stateEl.textContent = t('auth_bio_loading');
  stateEl.className = 'badge';
  try {
    const res = await api('/api/author/' + aid + '/card');
    if (state.authors.selectedId !== aid) return;
    state.authors.card = res;
    if (!res.available) {
      stateEl.textContent = t('auth_bio_no_java');
      bioEl.placeholder = t('auth_bio_no_java');
      return;
    }
    bioEl.disabled = false;
    if (saveBtn) saveBtn.disabled = false;
    bioEl.placeholder = t('auth_bio_ph');
    bioEl.value = res.bio || '';
    if (res.exists && (res.bio || '').trim()) {
      stateEl.textContent = t('auth_bio_in_store');
      stateEl.className = 'badge green';
    } else {
      stateEl.textContent = t('auth_bio_empty');
    }
  } catch (err) {
    if (state.authors.selectedId !== aid) return;
    stateEl.textContent = t('auth_bio_no_java');
  }
}

function filteredAuthorBooks() {
  const detail = state.authors.detail;
  if (!detail) return [];
  const q = ($('#authbooksq') ? $('#authbooksq').value.trim().toLowerCase() : '');
  const order = $('#authbooksorder') ? $('#authbooksorder').value : 'date';
  let list = (detail.books || []).slice();
  if (q) {
    list = list.filter(b =>
      String(b.book_name || '').toLowerCase().includes(q) ||
      String(b.category_name || '').toLowerCase().includes(q) ||
      String(b.book_id) === q ||
      String(b.book_date ?? '').includes(q)
    );
  }
  list.sort((a, b) => {
    if (order === 'name') return String(a.book_name || '').localeCompare(String(b.book_name || ''));
    if (order === 'category') {
      const c = String(a.category_name || '').localeCompare(String(b.category_name || ''));
      return c || String(a.book_name || '').localeCompare(String(b.book_name || ''));
    }
    if (order === 'id') return Number(a.book_id) - Number(b.book_id);
    const da = (a.book_date == null || a.book_date >= 99999) ? 999999 : Number(a.book_date);
    const db = (b.book_date == null || b.book_date >= 99999) ? 999999 : Number(b.book_date);
    return (da - db) || String(a.book_name || '').localeCompare(String(b.book_name || ''));
  });
  return list;
}

function updateAuthorBooksBulkBar(visibleRows) {
  const sel = state.authors.bookSel;
  const bar = $('#authbooksbulk');
  const cnt = $('#authbooksselcount');
  const allCb = $('#authbooksselall');
  if (bar) bar.style.display = sel.size ? '' : 'none';
  if (cnt) cnt.textContent = `${sel.size} ${t('books')}`;
  if (allCb) {
    const rows = visibleRows || filteredAuthorBooks();
    allCb.checked = rows.length > 0 && rows.every(r => sel.has(r.book_id));
  }
}

function renderAuthorBooks() {
  const detail = state.authors.detail;
  const tbody = $('#authbookstable') ? $('#authbookstable').querySelector('tbody') : null;
  if (!tbody || !detail) return;
  const rows = filteredAuthorBooks();
  $('#authbookscount').textContent = rows.length === detail.total
    ? `${detail.total}` : `${rows.length} / ${detail.total}`;
  if (!rows.length) {
    tbody.innerHTML = `<tr><td colspan="6" class="empty">${esc(detail.total ? t('no_rows') : t('auth_empty_books'))}</td></tr>`;
    updateAuthorBooksBulkBar(rows);
    return;
  }
  const sel = state.authors.bookSel;
  tbody.innerHTML = rows.map(b => {
    const badges = [];
    if (b.is_coauthor) badges.push(`<span class="badge gold">${esc(t('auth_coauthor'))}</span>`);
    if (b.hidden) badges.push(`<span class="badge">${esc(t('hidden'))}</span>`);
    if (b.has_text === false) badges.push(`<span class="badge red">${esc(t('no_text'))}</span>`);
    const dateTxt = (b.book_date != null && b.book_date < 99999) ? b.book_date : '—';
    return `
      <tr data-abid="${b.book_id}" class="${sel.has(b.book_id) ? 'selected' : ''}">
        <td class="cb"><input type="checkbox" data-acb="${b.book_id}" ${sel.has(b.book_id) ? 'checked' : ''}></td>
        <td class="num col-id">${b.book_id}</td>
        <td>
          <div class="bname">${esc(b.book_name || '—')} ${badges.join(' ')}</div>
        </td>
        <td class="small muted">${esc(b.category_name || '—')}</td>
        <td class="num col-date">${esc(dateTxt)}</td>
        <td class="col-act" style="white-space:nowrap">
          <button type="button" class="btn small" data-movebook="${b.book_id}">${esc(t('auth_move_book'))}</button>
          <button type="button" class="btn small ghost" data-openbook="${b.book_id}">${esc(t('book_open'))}</button>
        </td>
      </tr>`;
  }).join('');

  tbody.querySelectorAll('input[data-acb]').forEach(cb => {
    cb.onclick = ev => ev.stopPropagation();
    cb.onchange = () => {
      const id = Number(cb.dataset.acb);
      if (cb.checked) state.authors.bookSel.add(id);
      else state.authors.bookSel.delete(id);
      const tr = cb.closest('tr');
      if (tr) tr.classList.toggle('selected', cb.checked);
      updateAuthorBooksBulkBar(rows);
    };
  });
  tbody.querySelectorAll('tr[data-abid]').forEach(tr => {
    tr.onclick = ev => {
      if (ev.target.closest('button') || ev.target.closest('input')) return;
      const bid = Number(tr.dataset.abid);
      const cb = tr.querySelector(`input[data-acb="${bid}"]`);
      if (cb) {
        cb.checked = !cb.checked;
        cb.dispatchEvent(new Event('change'));
      }
    };
  });
  tbody.querySelectorAll('button[data-movebook]').forEach(btn => {
    btn.onclick = ev => {
      ev.stopPropagation();
      const bid = Number(btn.dataset.movebook);
      openAuthMoveDialog('move', [bid]);
    };
  });
  tbody.querySelectorAll('button[data-openbook]').forEach(btn => {
    btn.onclick = async ev => {
      ev.stopPropagation();
      const bid = Number(btn.dataset.openbook);
      $('#fq').value = String(bid);
      $('#fcat').value = 'all';
      switchTab('library', { keepBooks: true });
      await Promise.all([loadBooks(0), openBook(bid)]);
    };
  });
  updateAuthorBooksBulkBar(rows);
}

// Sort switcher (alpha / death / books) — preserves selected author
document.querySelectorAll('#authsort button[data-asort]').forEach(btn => {
  btn.onclick = () => {
    state.authors.order = btn.dataset.asort || 'alpha';
    loadAuthors(0, true);
  };
});
$('#asearch').onclick = () => loadAuthors(0, true);
$('#aq').onkeydown = ev => { if (ev.key === 'Enter') loadAuthors(0, true); };
$('#aempty').onchange = () => loadAuthors(0, true);
if ($('#authbooksq')) $('#authbooksq').oninput = () => renderAuthorBooks();
if ($('#authbooksorder')) $('#authbooksorder').onchange = () => renderAuthorBooks();

if ($('#authbooksselall')) {
  $('#authbooksselall').onchange = () => {
    const checked = $('#authbooksselall').checked;
    const rows = filteredAuthorBooks();
    rows.forEach(b => {
      if (checked) state.authors.bookSel.add(b.book_id);
      else state.authors.bookSel.delete(b.book_id);
    });
    renderAuthorBooks();
  };
}
if ($('#authbulkclearbtn')) {
  $('#authbulkclearbtn').onclick = () => {
    state.authors.bookSel.clear();
    renderAuthorBooks();
  };
}
if ($('#authbulkmovebtn')) {
  $('#authbulkmovebtn').onclick = () => {
    const ids = [...state.authors.bookSel];
    if (!ids.length) return toast(t('need_sel'), 'err');
    openAuthMoveDialog('move', ids);
  };
}

if ($('#authdeathhelpbtn')) {
  $('#authdeathhelpbtn').onclick = () => {
    const box = $('#authdeathhelp');
    if (box) box.style.display = box.style.display === 'none' ? '' : 'none';
  };
}

// Add new author from bottom toolbar
async function createNewAuthorFromFoot() {
  const nameEl = $('#newauthname');
  const deathEl = $('#newauthdeath');
  const name = nameEl ? nameEl.value.trim() : '';
  const death = deathEl ? deathEl.value.trim() : '';
  if (!name) return toast(t('enter_name'), 'err');
  const r = await run(() => api('/api/author', 'POST', { action: 'create', name, death }));
  if (!r || !r.result) return;
  if (nameEl) nameEl.value = '';
  if (deathEl) deathEl.value = '';
  toast(t('author_created', { n: r.result.name, id: r.result.id }));
  if (r.result.similar && r.result.similar.length) {
    toast(t('similar_authors') + ' ' + r.result.similar.map(x => x.author_name).join(' · '));
  }
  state.authors.selectedId = r.result.id;
  await loadAuthors(0, true);
}
if ($('#addauthbtn')) $('#addauthbtn').onclick = createNewAuthorFromFoot;
if ($('#newauthname')) $('#newauthname').onkeydown = ev => { if (ev.key === 'Enter') createNewAuthorFromFoot(); };
if ($('#newauthdeath')) $('#newauthdeath').onkeydown = ev => { if (ev.key === 'Enter') createNewAuthorFromFoot(); };

// Save author profile edits
if ($('#authsavebtn')) {
  $('#authsavebtn').onclick = async () => {
    const detail = state.authors.detail;
    if (!detail) return;
    const aid = detail.author.author_id;
    const name = $('#autheditname').value.trim();
    const death = $('#autheditdeath').value.trim();
    if (!name) return toast(t('enter_name'), 'err');
    const payload = { action: 'update', id: aid, name, death };
    const origText = $('#autheditdeath').dataset.origText || '';
    const origNum = $('#autheditdeath').dataset.origNumber || '';
    if (death === origText && origNum !== '') payload.death_number = Number(origNum);
    const r = await run(() => api('/api/author', 'POST', payload));
    if (r && r.result) {
      toast(t('saved'));
      if (r.result.death_label) toast(t('death_set', { d: r.result.death_label }));
    }
    await loadAuthors(authorOffset, true);
  };
}

// Save author biography card into store/author
if ($('#authbiosave')) {
  $('#authbiosave').onclick = async () => {
    const detail = state.authors.detail;
    if (!detail) return;
    const aid = detail.author.author_id;
    const bio = $('#authbio').value;
    const r = await run(() => api('/api/author/card', 'POST', { id: aid, bio }));
    if (r && r.result) {
      toast(t('auth_bio_saved'));
      if ($('#authbiomsg')) $('#authbiomsg').textContent = t('saved');
      loadAuthorBio(aid);
    }
  };
}

// Delete author (when 0 books)
if ($('#authdelbtn')) {
  $('#authdelbtn').onclick = async () => {
    const detail = state.authors.detail;
    if (!detail) return;
    const a = detail.author;
    if (!confirm(t('confirm_del_author', { n: a.author_name }))) return;
    const r = await run(() => api('/api/author', 'POST', { action: 'delete', id: a.author_id }));
    if (!r) return;
    state.authors.selectedId = null;
    await loadAuthors(authorOffset, false);
  };
}

// Copy author profile + book list (like classic Shamela right-click copy)
if ($('#authcopybtn')) {
  $('#authcopybtn').onclick = async () => {
    const detail = state.authors.detail;
    if (!detail) return;
    const a = detail.author;
    const lines = [`${a.author_name} (${a.death_label || '—'})`];
    if (state.authors.card && state.authors.card.bio) {
      lines.push('', state.authors.card.bio.trim());
    }
    if (detail.books && detail.books.length) {
      lines.push('', ...detail.books.map((b, i) =>
        `${i + 1}. ${b.book_name}${b.category_name ? ' — ' + b.category_name : ''}`));
    }
    const text = lines.join('\n');
    try {
      await navigator.clipboard.writeText(text);
      toast(t('auth_copied'));
    } catch (err) {
      const ta = document.createElement('textarea');
      ta.value = text;
      document.body.appendChild(ta);
      ta.select();
      document.execCommand('copy');
      ta.remove();
      toast(t('auth_copied'));
    }
  };
}

// Browse this author's books in main Library tab
if ($('#authopenlibbtn')) {
  $('#authopenlibbtn').onclick = async () => {
    const detail = state.authors.detail;
    if (!detail) return;
    const aid = detail.author.author_id;
    $('#fq').value = '';
    $('#fcat').value = 'all';
    state.books.author = aid;
    state.selection.clear();
    switchTab('library', { keepBooks: true });
    await loadBooks(0);
  };
}

// Merge author using searchable modal
if ($('#authmergebtn')) {
  $('#authmergebtn').onclick = () => {
    const detail = state.authors.detail;
    if (!detail) return;
    openAuthMoveDialog('merge', []);
  };
}

/* ---------------- Move Book(s) / Merge Author Searchable Modal ---------------- */
let authMoveTimer = null;

function closeAuthMoveDlg() {
  if ($('#authmovedlg')) $('#authmovedlg').style.display = 'none';
  state.authors.move = null;
}

async function refreshAuthMoveChoices() {
  const m = state.authors.move;
  if (!m) return;
  const q = $('#authmovesearch').value.trim();
  const params = new URLSearchParams({ q, order: q ? 'alpha' : 'books', limit: 40 });
  const data = await api('/api/authors?' + params.toString());
  const box = $('#authmovelist');
  const list = (data.authors || []).filter(a => Number(a.author_id) !== Number(m.fromId));
  if (!list.length) {
    box.innerHTML = `<div class="small muted" style="padding:8px">${esc(t('no_rows'))}</div>`;
    return;
  }
  box.innerHTML = list.map(a => `
    <button type="button" class="authmoveitem ${Number(a.author_id) === Number(m.toId) ? 'active' : ''}"
            data-target-aid="${a.author_id}" data-target-name="${esc(a.author_name)}">
      <span>${esc(a.author_name)}
        <span class="small muted">(${esc(formatAuthorDeath(a))})</span>
      </span>
      <span class="small muted">#${a.author_id} · ${a.books} ${esc(t('books'))}</span>
    </button>`).join('');
  box.querySelectorAll('button[data-target-aid]').forEach(btn => {
    btn.onclick = () => {
      m.toId = Number(btn.dataset.targetAid);
      m.toName = btn.dataset.targetName;
      if ($('#authmovenewname')) $('#authmovenewname').value = '';
      $('#authmovepicked').textContent = t('picked_author', { n: m.toName, id: m.toId });
      box.querySelectorAll('button[data-target-aid]').forEach(b =>
        b.classList.toggle('active', Number(b.dataset.targetAid) === m.toId));
    };
  });
}

function openAuthMoveDialog(mode, bookIds) {
  const detail = state.authors.detail;
  if (!detail) return;
  const a = detail.author;
  state.authors.move = {
    mode,
    fromId: a.author_id,
    fromName: a.author_name,
    bookIds: (bookIds || []).slice(),
    toId: null,
    toName: ''
  };
  const isMerge = mode === 'merge';
  $('#authmovetitle').textContent = isMerge ? t('auth_merge_modal_title') : t('auth_move_modal_title');
  $('#authmoverun').textContent = isMerge ? t('auth_merge_confirm') : t('auth_move_confirm');
  if (isMerge) {
    $('#authmoveinfo').textContent = t('auth_merge_banner', { a: a.author_name, c: detail.total || 0 });
  } else if (bookIds.length === 1) {
    const bk = (detail.books || []).find(b => b.book_id === bookIds[0]);
    $('#authmoveinfo').textContent = t('auth_move_banner_one', {
      b: bk ? bk.book_name : ('#' + bookIds[0]),
      a: a.author_name
    });
  } else {
    $('#authmoveinfo').textContent = t('auth_move_banner_many', {
      c: bookIds.length,
      a: a.author_name
    });
  }
  const hasCo = !isMerge && (detail.books || []).some(b =>
    bookIds.includes(b.book_id) && (b.is_coauthor || String(b.authors || '').includes(',')));
  $('#authmovenewbox').style.display = isMerge ? 'none' : '';
  $('#authmovereplacewrap').style.display = hasCo ? '' : 'none';
  $('#authmovereplaceall').checked = false;
  $('#authmovesearch').value = '';
  $('#authmovenewname').value = '';
  $('#authmovenewdeath').value = '';
  $('#authmovepicked').textContent = '';
  $('#authmovedlg').style.display = '';
  refreshAuthMoveChoices();
  $('#authmovesearch').focus();
}

if ($('#authmovesearch')) {
  $('#authmovesearch').oninput = () => {
    clearTimeout(authMoveTimer);
    authMoveTimer = setTimeout(refreshAuthMoveChoices, 200);
  };
}
if ($('#authmovenewname')) {
  $('#authmovenewname').oninput = () => {
    const m = state.authors.move;
    if (m && $('#authmovenewname').value.trim()) {
      m.toId = null;
      m.toName = '';
      $('#authmovepicked').textContent = '';
      document.querySelectorAll('#authmovelist .authmoveitem').forEach(el => el.classList.remove('active'));
    }
  };
}
if ($('#authmovex')) $('#authmovex').onclick = closeAuthMoveDlg;
if ($('#authmovecancel')) $('#authmovecancel').onclick = closeAuthMoveDlg;
if ($('#authmovedlg')) {
  $('#authmovedlg').onclick = ev => { if (ev.target === $('#authmovedlg')) closeAuthMoveDlg(); };
}
if ($('#authmoverun')) {
  $('#authmoverun').onclick = async () => {
    const m = state.authors.move;
    if (!m) return;
    if (m.mode === 'merge') {
      if (!m.toId) return toast(t('auth_move_need_target'), 'err');
      if (!confirm(t('confirm_merge_author', { a: m.fromName, b: m.toName }))) return;
      const r = await run(() => api('/api/author', 'POST', {
        action: 'merge', from: m.fromId, into: m.toId
      }));
      if (!r) return;
      toast(t('auth_merged_done', { a: m.fromName, b: m.toName, c: r.result ? r.result.books : 0 }));
      state.authors.selectedId = m.toId;
      closeAuthMoveDlg();
      await loadAuthors(authorOffset, true);
      loadCategories();
      return;
    }
    const newName = $('#authmovenewname') ? $('#authmovenewname').value.trim() : '';
    const newDeath = $('#authmovenewdeath') ? $('#authmovenewdeath').value.trim() : '';
    if (!m.toId && !newName) return toast(t('auth_move_need_target'), 'err');
    const payload = {
      book_ids: m.bookIds,
      from_author_id: m.fromId,
      replace_all: Boolean($('#authmovereplaceall') && $('#authmovereplaceall').checked)
    };
    if (m.toId) payload.to_author_id = m.toId;
    else {
      payload.new_author_name = newName;
      if (newDeath) payload.new_author_death = newDeath;
    }
    const r = await run(() => api('/api/author/move-books', 'POST', payload));
    if (!r || !r.result) return;
    const res = r.result;
    toast(t('auth_moved_done', { c: res.moved, n: res.to_name }));
    if (res.similar && res.similar.length) {
      toast(t('similar_authors') + ' ' + res.similar.map(x => x.author_name).join(' · '));
    }
    state.authors.bookSel.clear();
    closeAuthMoveDlg();
    await loadAuthors(authorOffset, true);
    loadCategories();
  };
}

/* -------------------------------------------------------------- order */
async function initOrder() {
  if (!state.categories.length) await loadCategories();
  if (!$('#ocat').value) $('#ocat').value = state.categories[0] ? state.categories[0].category_id : '';
  loadOrder();
}

async function loadOrder() {
  const cat = $('#ocat').value;
  if (!cat) return;
  const data = await api('/api/order?cat=' + cat);
  state.order = data;
  const forced = data.forced && data.forced.seq && data.forced.seq.length;
  $('#ostate').innerHTML = forced
    ? `<span class="badge gold">${t('forced')}</span> ${data.forced.applied_at || ''}`
    : `<span class="badge">${t('not_forced')}</span>` +
      (data.orphans ? ` <span class="badge red">${data.orphans} ${t('chk_no_author')}</span>` : '');
  const mine = forced ? data.forced.seq.map(id =>
    data.app_order.find(b => b.book_id === id)).filter(Boolean) : data.app_order.slice();
  // any book not in the saved sequence (newly added) goes to the end
  data.app_order.forEach(b => { if (!mine.some(m => m.book_id === b.book_id)) mine.push(b); });
  renderOrderList($('#omine'), mine, true);
  renderOrderList($('#oapp'), data.app_order, false);
}

function renderOrderList(list, rows, editable) {
  list.innerHTML = rows.map((r, i) => `
    <li ${editable ? 'draggable="true"' : ''} data-id="${r.book_id}">
      <span class="pos">${i + 1}</span>
      <span class="nm">${esc(r.book_name)}${r.hidden ? ' <span class="badge red">' + t('hidden') + '</span>' : ''}</span>
      <span class="au">${esc(r.author_name || '—')} · ${r.date ?? r.book_date ?? ''}</span>
      ${editable ? `<span class="arrows">
        <button class="btn small" data-mv="up">↑</button>
        <button class="btn small" data-mv="down">↓</button></span>` : ''}
    </li>`).join('') || `<li class="empty">${t('empty_cat')}</li>`;
  if (editable) {
    makeSortable(list);
    list.querySelectorAll('button[data-mv]').forEach(btn => btn.onclick = ev => {
      ev.stopPropagation();
      const li = btn.closest('li');
      const other = btn.dataset.mv === 'up' ? li.previousElementSibling : li.nextElementSibling;
      if (!other) return;
      if (btn.dataset.mv === 'up') list.insertBefore(li, other);
      else list.insertBefore(other, li);
      renumber(list);
    });
  }
}

function renumber(list) {
  list.querySelectorAll('li').forEach((li, i) => {
    const pos = li.querySelector('.pos');
    if (pos) pos.textContent = i + 1;
  });
}

$('#oload').onclick = loadOrder;
$('#ocat').onchange = loadOrder;

$('#oalpha').onclick = () => {
  const list = $('#omine');
  const items = [...list.querySelectorAll('li')].sort((a, b) =>
    a.querySelector('.nm').textContent.trim().localeCompare(b.querySelector('.nm').textContent.trim(), 'ar'));
  items.forEach(li => list.appendChild(li));
  renumber(list);
};

$('#oapply').onclick = async () => {
  const list = $('#omine');
  const ids = [...list.querySelectorAll('li')].map(li => Number(li.dataset.id));
  const cat = state.categories.find(c => String(c.category_id) === String($('#ocat').value));
  if (!confirm(t('confirm_apply_order', { n: cat ? cat.category_name : '', c: ids.length }))) return;
  const res = await run(() => api('/api/order/apply', 'POST', { category: Number($('#ocat').value), ids }));
  if (res) toast(t('applied', { c: ids.length }), 'ok');
  loadOrder(); loadCategories();
};

$('#orestore').onclick = async () => {
  if (!confirm(t('confirm_restore'))) return;
  const res = await run(() => api('/api/order/restore', 'POST', { category: Number($('#ocat').value) }));
  if (res) toast(t('restored', { c: res.result.restored }), 'ok');
  loadOrder(); loadCategories();
};

/* ---------------------------------------------------------- integrity */
async function loadErrorLog() {
  try {
    const data = await api('/api/log?errors=1&lines=80');
    $('#logpath').textContent = data.path;
    $('#errorlog').textContent = data.lines.length ? data.lines.join('\n') : t('log_empty');
  } catch (e) {
    $('#errorlog').textContent = e.message;
  }
}
$('#reloadlog').onclick = loadErrorLog;

async function loadIntegrity() {
  const data = await api('/api/integrity');
  loadErrorLog();
  const box = $('#checks');
  box.innerHTML = data.checks.map(c => `
    <div class="item ${c.count ? (c.severity === 'info' ? '' : 'bad') : 'ok'}">
      <span class="n">${c.count}</span>
      <span class="t"><b>${t('chk_' + c.key)}</b><span>${t('chk_' + c.key + '_s')}</span></span>
      ${c.count && c.items.length ? `<button class="btn small" data-show="${c.key}">${t('show')}</button>` : ''}
    </div>`).join('') + `<div class="pad small">${t('closed_reminder')}</div>`;
  box.querySelectorAll('button[data-show]').forEach(btn => btn.onclick = () => {
    const check = data.checks.find(c => c.key === btn.dataset.show);
    const lines = check.items.map(i => Object.values(i).join(' · ')).join('\n');
    alert(check.key + ' (' + check.count + ')\n\n' + lines);
  });
}
$('#rerun').onclick = loadIntegrity;

/* ------------------------------------------------------------ backups */
async function loadBackups() {
  const data = await api('/api/backups');
  $('#bakkeep').value = state.info.settings.backup_keep ?? 25;
  $('#autoindex').checked = !!state.info.settings.auto_index;
  const body = $('#baktable').querySelector('tbody');
  if (!data.backups.length) {
    body.innerHTML = `<tr><td colspan="4" class="empty">${t('no_backups')}</td></tr>`;
    return;
  }
  body.innerHTML = data.backups.map(b => `
    <tr>
      <td class="mono">${esc(b.name)}</td>
      <td class="num">${(b.size / 1048576).toFixed(1)} MB</td>
      <td>${esc(b.time)}</td>
      <td><button class="btn small" data-restore="${esc(b.name)}">${t('restore')}</button></td>
    </tr>`).join('');
  body.querySelectorAll('button[data-restore]').forEach(btn => btn.onclick = async () => {
    const name = btn.dataset.restore;
    if (!confirm(t('confirm_restore_backup', { n: name }))) return;
    const r = await run(() => api('/api/backup', 'POST', { action: 'restore', name }));
    if (r) toast(t('backup_restored', { n: name }), 'ok');
    loadBackups(); loadCategories();
    oldReconcileIfLoaded({ check_all: true });
    trReconcileIfLoaded({ check_all: true });
  });
}
$('#baknow').onclick = async () => {
  const r = await run(() => api('/api/backup', 'POST', { action: 'create' }));
  if (r) toast(t('backup_created', { n: r.backup }), 'ok');
  loadBackups();
};
$('#savesettings').onclick = async () => {
  await run(() => api('/api/settings', 'POST',
    { backup_keep: Number($('#bakkeep').value), auto_index: $('#autoindex').checked }));
  toast(t('settings_saved'), 'ok');
};

/* ------------------------------------------------------------ run/errors */
async function run(fn, quiet) {
  try {
    const res = await fn();
    if (res && res.backup) toast(t('backup_taken', { n: res.backup }));
    else if (res && res.ok && !quiet && res.backup === null) { /* silent */ }
    if (res && res.index && res.index.ok === false) {
      const why = res.index.detail || res.index.reason || '';
      toast(t('index_off') + (why ? ' — ' + why : ''), 'err');
    } else if (res && res.index && res.index.done) {
      toast(t('index_done', { c: res.index.done }), 'ok');
    }
    return res;
  } catch (e) {
    toast(e.message, 'err');
    return null;
  }
}

  /* ================================================================== */
/* 4.6 — importing text documents as books                            */
/* ================================================================== */
state.import = { files: [], author: null, inspected: null, job: null, poll: null, pollErrors: 0 };

function impOptions() {
  const marker = $('#impmarker').checked ? ($('#impmarkertext').value || '').trim() : '';
  return {
    page_chars: Number($('#imppagechars').value) || 1800,
    title_mode: $('#imptitlemode').value || 'auto',
    page_marker: marker || null,
    author_id: state.import.author ? state.import.author.author_id : null,
    author_name: $('#impauthor').value.trim() || null,
    category: Number($('#impcat').value) || null,
    date: ($('#impdate').value || '').trim() || null,
    betaka: $('#impbetaka').value.trim() || null,
    name: $('#impname').value.trim() || null,
    smallest_first: $('#imponlyone').checked ? false : $('#imponesmallest').checked,
    one_book: $('#imponlyone').checked,
    allow_duplicate: $('#impdup').checked
  };
}

function impKind(kind) {
  const map = { text: 'imp_kind_text', docx: 'imp_kind_docx', doc: 'imp_kind_doc',
                html: 'imp_kind_html', rtf: 'imp_kind_rtf', zip: 'imp_kind_zip',
                bok: 'imp_kind_bok' };
  return map[kind] ? t(map[kind]) : (kind || '—');
}

function impRender() {
  const rows = state.import.files;
  const body = $('#imptable tbody');
  if (!body) return;
  body.innerHTML = rows.length ? rows.map((f, i) => `
      <tr data-i="${i}">
        <td class="name" title="${esc(f.path || '')}">${esc(f.name)}${f.inside
          ? ` <span class="small muted">(${esc(f.inside)})</span>` : ''}${f.kind === 'bok'
          ? `<br><span class="small muted">${esc(t('imp_bok_note'))}${f.books
              ? ' · ' + esc(t('imp_bok_books', { n: f.books.length })) : ''}</span>` : ''}</td>
        <td>${esc(impKind(f.kind))}</td>
        <td class="num">${f.size ? Math.max(1, Math.round(f.size / 1024)) + ' KB' : '—'}</td>
        <td class="num pages">${f.pages == null ? '—' : f.pages}</td>
        <td class="num titles">${f.titles == null ? '—' : f.titles}</td>
        <td class="col-act"><button class="btn small ghost" data-drop="${i}" title="✕">✕</button></td>
      </tr>`).join('')
    : `<tr><td colspan="6" class="small muted">${esc(t('imp_empty'))}</td></tr>`;
  body.querySelectorAll('[data-drop]').forEach(btn => btn.onclick = () => {
    state.import.files.splice(Number(btn.dataset.drop), 1);
    state.import.inspected = null;
    impRender();
    $('#impsummary').textContent = '';
  });
  $('#impstate').textContent = rows.length ? t('imp_added', { n: rows.length }) : '';
  $('#impwarn').textContent = rows.length > 20 ? t('imp_big_warn') : '';
  const done = rows.filter(f => f.pages != null);
  $('#impsummary').textContent = done.length
    ? t('imp_summary', { n: done.length,
                         p: done.reduce((a, f) => a + (f.pages || 0), 0),
                         t: done.reduce((a, f) => a + (f.titles || 0), 0) })
    : '';
}

function impSkipped(result) {
  const box = $('#impskipped');
  if (!box) return;
  const rows = (result && result.skipped) || [];
  const more = (result && result.skipped_more) || 0;
  if (!rows.length) { box.innerHTML = ''; return; }
  box.innerHTML = `<div>${esc(t('imp_skipped'))}</div>` + '<ul>' + rows.slice(0, 40)
    .map(r => `<li><b>${esc(r.name)}</b> — ${esc(r.reason)}</li>`).join('') + '</ul>'
    + (more ? `<div>${esc(t('imp_skipped_more', { n: more }))}</div>` : '');
}

function impPush(entry) {
  if (!entry || !entry.path) return;
  const known = state.import.files.some(f => f.path === entry.path && f.inside === entry.inside);
  if (!known) state.import.files.push(entry);
}

async function impUploadFiles(fileList) {
  if (!fileList || !fileList.length) return;
  for (const file of fileList) {
    const data = await new Promise((resolve, reject) => {
      const reader = new FileReader();
      reader.onload = () => resolve(String(reader.result || ''));
      reader.onerror = () => reject(new Error('could not read ' + file.name));
      reader.readAsDataURL(file);
    });
    const b64 = data.includes(',') ? data.split(',', 2)[1] : data;
    const res = await run(() => api('/api/import/upload', 'POST', { name: file.name, data: b64 }));
    if (res && res.result) impPush(res.result);
  }
  impRender();
}

$('#impfiles').addEventListener('change', async ev => {
  const files = Array.from(ev.target.files || []);
  ev.target.value = '';
  await impUploadFiles(files);
});
$('#impscan').onclick = async () => {
  const path = $('#imppath').value.trim();
  if (!path) return toast(t('enter_name'), 'err');
  const res = await run(() => api('/api/import/scan', 'POST', { paths: [path] }));
  const result = (res && res.result) || {};
  const list = result.files || [];
  list.forEach(impPush);
  impRender();
  impSkipped(result);
  toast(list.length ? t('imp_found', { n: list.length }) : t('imp_none_found'),
        list.length ? 'ok' : 'err');
};
$('#impclear').onclick = () => {
  state.import.files = [];
  state.import.inspected = null;
  impRender();
  $('#impskipped').innerHTML = '';
  $('#impresult').style.display = 'none';
};
$('#impauthor').addEventListener('focus', impAuthorHints);
let impHintTimer = null;
$('#impauthor').addEventListener('input', () => {
  state.import.author = null;
  $('#impauthorstate').textContent = '';
  clearTimeout(impHintTimer);
  impHintTimer = setTimeout(impAuthorHints, 250);
});
$('#impauthor').addEventListener('change', () => {
  const name = $('#impauthor').value.trim().toLowerCase();
  const hit = (state.authorHints || []).find(a => (a.author_name || '').toLowerCase() === name);
  state.import.author = hit || null;
  $('#impauthorstate').textContent = hit
    ? t('picked_author', { n: hit.author_name, id: hit.author_id }) : '';
});
async function impAuthorHints() {
  if ($('#tab-import').style.display === 'none') return;
  const list = await run(() => authorChoices($('#impauthor').value.trim()), true);
  if (!list) return;
  state.authorHints = list;
  const dl = $('#authorhints');
  if (dl) dl.innerHTML = list.map(a => `<option value="${esc(a.author_name)}"></option>`).join('');
}
$('#impauthorpick').onclick = async () => {
  const panel = $('#impauthorpanel');
  if (panel.style.display !== 'none') { panel.style.display = 'none'; return; }
  const list = await run(() => authorChoices($('#impauthor').value.trim()));
  if (!list) return;
  state.authorHints = list;
  panel.innerHTML = list.length
    ? list.map(a => `<button class="btn small" data-aid="${a.author_id}">
         ${esc(a.author_name)}${a.death_text ? ` <span class="small muted">(${esc(a.death_text)})</span>` : ''}
         <span class="small muted">· ${a.books}</span></button>`).join('')
    : `<span class="small muted">${t('no_rows')}</span>`;
  panel.style.display = '';
  panel.querySelectorAll('button[data-aid]').forEach(btn => btn.onclick = () => {
    const hit = list.find(a => String(a.author_id) === btn.dataset.aid);
    if (!hit) return;
    state.import.author = hit;
    $('#impauthor').value = hit.author_name;
    $('#impauthorstate').textContent = t('picked_author', { n: hit.author_name, id: hit.author_id });
    panel.style.display = 'none';
  });
};

$('#impinspect').onclick = async () => {
  if (!state.import.files.length) return toast(t('imp_nothing'), 'err');
  $('#impsummary').textContent = t('imp_scanning');
  let res = null;
  try {
    res = await api('/api/import/inspect', 'POST',
      Object.assign({ files: state.import.files.map(f => ({ path: f.path, name: f.name })) },
                    impOptions()));
  } catch (err) {
    $('#impsummary').textContent = String(err.message || err);
    toast(String(err.message || err), 'err');
    return;
  }
  const result = res && res.result;
  if (!result) { $('#impsummary').textContent = t('failed'); return; }
  const byPath = {};
  result.files.forEach(f => { byPath[f.path] = f; });
  state.import.files.forEach(f => {
    const hit = byPath[f.path];
    f.pages = hit ? hit.pages : null;
    f.titles = hit ? hit.titles : null;
    f.books = hit && hit.books ? hit.books : null;
  });
  state.import.inspected = result;
  impRender();
  const warn = [];
  if (result.books_count_preview === 0) warn.push(t('imp_nothing'));
  result.errors.forEach(e => warn.push(`${e.name}: ${e.error}`));
  $('#impwarn').textContent = warn.join(' · ');
  $('#impsummary').textContent = t('imp_ready', { c: result.chars, id: result.next_id });
};

function impShowResult(result, cancelled) {
  const box = $('#impresult');
  box.style.display = '';
  const books = (result && result.books) || [];
  const errors = (result && result.errors) || [];
  const lines = books.map(b => `<li>${esc(t('imp_book_line', { name: b.name, pages: b.pages,
                                                               titles: b.titles, id: b.id }))}</li>`);
  const headline = cancelled
    ? esc(t('imp_cancelled')) + (books.length ? ' — ' + esc(t('imp_done', {
        n: books.length, p: result.pages || 0, t: result.titles || 0
      })) : '')
    : esc(t('imp_done', { n: books.length, p: result.pages || 0, t: result.titles || 0 }));
  box.innerHTML = `<div class="${cancelled ? 'warn' : 'ok'}">${headline}</div>`
    + (lines.length ? `<ul>${lines.join('')}</ul>` : '')
    + (errors.length
        ? `<div class="bad" style="margin-top:8px">${esc(t('imp_errors'))}</div>
           <ul>${errors.map(e => `<li>${esc(e.name)}: ${esc(e.error)}</li>`).join('')}</ul>`
        : '');
  if (cancelled) toast(t('imp_cancelled'));
  else toast(t('imp_done', { n: books.length, p: result.pages || 0, t: result.titles || 0 }), 'ok');
  state.import.files.forEach(f => { f.pages = null; f.titles = null; });
  impRender();
  loadCategories();
  loadBooks(0);
}

function impStopUiReset() {
  if (state.import.poll) { clearTimeout(state.import.poll); state.import.poll = null; }
  $('#imprun').disabled = false;
  $('#impinspect').disabled = false;
  if ($('#impstopbtn')) {
    $('#impstopbtn').style.display = 'none';
    $('#impstopbtn').disabled = false;
    $('#impstopbtn').textContent = t('old_stop');
  }
  if ($('#impprog')) $('#impprog').style.display = 'none';
}

async function impPoll() {
  const job = state.import && state.import.job;
  if (!job) return;
  try {
    const snap = await api('/api/olddb/job?id=' + encodeURIComponent(job.id));
    state.import.pollErrors = 0;
    state.import.job = snap;
    const total = Math.max(snap.total || 0, snap.done || 0, 1);
    const pct = Math.max(0, Math.min(100, (100 * (snap.done || 0)) / total)) + '%';
    if ($('#impbar')) $('#impbar').style.width = pct;
    if ($('#impcurrent')) {
      $('#impcurrent').textContent = t('imp_progress', {
        w: snap.written || 0, f: snap.failed || 0, d: snap.done || 0, t: snap.total || 0
      }) + (snap.current ? ' · ' + snap.current : '');
    }
    if (snap.running) {
      state.import.poll = setTimeout(impPoll, 500);
      return;
    }
    state.import.job = null;
    impStopUiReset();
    $('#impsummary').textContent = snap.cancelled ? t('imp_cancelled') : '';
    if (snap.error && !snap.cancelled) {
      $('#impsummary').textContent = snap.error;
      toast(snap.error, 'err');
    } else if (snap.result) {
      impShowResult(snap.result, !!snap.cancelled);
    } else if (snap.cancelled) {
      toast(t('imp_cancelled'));
    }
    try {
      state.info = await api('/api/info');
      renderHeader();
    } catch (e) { /* ignore */ }
    oldReconcileIfLoaded({ check_all: true });
    trReconcileIfLoaded({ check_all: true });
  } catch (err) {
    state.import.pollErrors = (state.import.pollErrors || 0) + 1;
    if (state.import.pollErrors < 5 && state.import.job && state.import.job.running) {
      state.import.poll = setTimeout(impPoll, 1200);
      return;
    }
    impStopUiReset();
    $('#impsummary').textContent = '';
    toast(String(err.message || err), 'err');
  }
}

async function impStop() {
  const job = state.import && state.import.job;
  if (!job) return;
  const btn = $('#impstopbtn');
  if (btn) {
    btn.disabled = true;
    btn.textContent = t('imp_stopping');
  }
  $('#impsummary').textContent = t('imp_stopping');
  try {
    await api('/api/import/cancel', 'POST', { id: job.id });
  } catch (err) {
    if (btn) {
      btn.disabled = false;
      btn.textContent = t('old_stop');
    }
    toast(String(err.message || err), 'err');
  }
}
if ($('#impstopbtn')) $('#impstopbtn').onclick = impStop;

$('#imprun').onclick = async () => {
  if (!state.import.files.length) return toast(t('imp_nothing'), 'err');
  const options = impOptions();
  const bokCount = state.import.files.filter(f => f.kind === 'bok').length;
  const textCount = state.import.files.length - bokCount;
  const bookCount = options.one_book ? 1 : textCount;
  const extra = bokCount ? (LANG === 'ar'
    ? ` و${bokCount} ملف bok ببرنامج الاستيراد` : ` and ${bokCount} bok file(s) via the importer`)
    : '';
  const question = (LANG === 'ar'
    ? `استيراد ${textCount} ملفًا في ${bookCount} كتابًا${extra}؟`
    : `Import ${textCount} file(s) as ${bookCount} book(s)${extra}?`);
  if (!confirm(question)) return;
  if (state.import.poll) { clearTimeout(state.import.poll); state.import.poll = null; }
  $('#impsummary').textContent = t('imp_running');
  $('#imprun').disabled = true;
  $('#impinspect').disabled = true;
  if ($('#impstopbtn')) {
    $('#impstopbtn').style.display = '';
    $('#impstopbtn').disabled = false;
    $('#impstopbtn').textContent = t('old_stop');
  }
  if ($('#impprog')) $('#impprog').style.display = '';
  if ($('#impbar')) $('#impbar').style.width = '0%';
  if ($('#impcurrent')) $('#impcurrent').textContent = '';
  const body = Object.assign({ files: state.import.files.map(f => ({ path: f.path, name: f.name })) },
                             options);
  try {
    const res = await api('/api/import/start', 'POST', body);
    if (res && res.backup) toast(t('backup_taken', { n: res.backup }));
    state.import.job = res.job;
    state.import.pollErrors = 0;
    impPoll();
  } catch (err) {
    impStopUiReset();
    $('#impsummary').textContent = String(err.message || err);
    toast(String(err.message || err), 'err');
  }
};

/* ------------------------------------- 4.10: the old Shamela library ------ */
const OLD_KIND = {
  new:         { key: 'old_k_new',     group: 'new',     chip: 'is-new' },
  dup_library: { key: 'old_k_dupe',    group: 'dupe',    chip: 'is-dupe' },
  dup_edition: { key: 'old_k_edition', group: 'dupe',    chip: 'is-dupe' },
  dup_state:   { key: 'old_k_state',   group: 'dupe',    chip: 'is-dupe' },
  missing:     { key: 'old_k_missing', group: 'missing', chip: 'is-missing' },
};
const OLD_PAGE = 300;                      // rows drawn at once; the search narrows the rest
const OLD_PATH_KEY = 'shamela-editor-old-path';

function oldLoaded() { return !!(state.old && state.old.data); }

function oldGroup(kind) { return (OLD_KIND[kind] || OLD_KIND.new).group; }

function oldVisible() {
  const data = state.old.data;
  if (!data) return [];
  const q = ($('#oldq') && $('#oldq').value || '').trim().toLowerCase();
  const tab = state.old.tab;
  return (data.books || []).filter(b => {
    if (oldGroup(b.kind) !== tab) return false;
    if (!oldCatFilter(b)) return false;
    if (!q) return true;
    return (b.name || '').toLowerCase().includes(q)
      || (b.author || '').toLowerCase().includes(q)
      || String(b.bkid) === q;
  });
}

function oldSelectable(kind) {
  if (kind === 'missing') return false;
  return true;
}

function oldPolicyIds() {
  const data = state.old.data;
  if (!data) return [];
  const force = $('#poldforce') && $('#poldforce').checked;
  const edit = $('#poldedit') && $('#poldedit').checked;
  const taken = $('#poldstate') && $('#poldstate').checked;
  return (data.books || []).filter(b => {
    if (b.kind === 'new') return true;
    if (b.kind === 'dup_library') return !!force;
    if (b.kind === 'dup_edition') return !!edit;
    if (b.kind === 'dup_state') return !!taken;
    return false;
  }).map(b => b.bkid);
}

function oldSelectPolicy() {
  state.old.sel = new Set(oldPolicyIds());
  oldRender();
}

function initOld() {
  const box = $('#oldpath');
  if (!box) return;
  if (!box.value) box.value = localStorage.getItem(OLD_PATH_KEY) || '';
  oldRender();
  oldLoadCached();                     // 4.11.11: a library scanned before opens instantly
}

function oldBookCat(book) {
  // 0 is what the old catalogue stores for «no category», so 0 and empty are one row,
  // named «بلا قسم» — otherwise such books would look like a category called «—».
  const cat = book.cat;
  if (cat === null || cat === undefined || cat === '' || Number(cat) === 0) return '';
  return String(cat);
}

function oldCatFilter(book) {
  const cat = state.old && state.old.cat;
  if (cat === null || cat === undefined) return true;      // every category
  return oldBookCat(book) === String(cat);                 // '' is «بلا قسم»
}

// 4.11.12: the old library's own category order. `cat_order` comes from the scan and is the
// order of 0cat in the source (its `catord`, or the table's row order), so the list can be
// shown as that library shows it instead of by how many books each category happens to hold.
const OLD_CAT_SORT_KEY = 'shamela.old.catsort';

function oldCatMode() {
  const box = $('#oldcatsort');
  const stored = localStorage.getItem(OLD_CAT_SORT_KEY);
  if (box && box.dataset.ready) return box.value;
  return stored || 'source';
}

function oldCatRank() {
  const data = state.old && state.old.data;
  const map = new Map();
  ((data && data.cat_order) || []).forEach((row, index) => {
    if (row && row.old_id !== null && row.old_id !== undefined) {
      map.set(String(row.old_id), index);
    }
  });
  return map;
}

function oldCatStats() {
  const data = state.old && state.old.data;
  if (!data) return [];
  const q = ($('#oldcatq') && $('#oldcatq').value || '').trim().toLowerCase();
  const map = new Map();
  (data.books || []).forEach(b => {
    const key = oldBookCat(b);
    let row = map.get(key);
    if (!row) {
      row = { cat: key === '' ? '' : b.cat,
              name: (key === '' ? '' : (b.cat_name || '')) || (key === ''
                ? t('old_cat_none') : (b.cat_name || '—')),
              total: 0, new: 0, dupe: 0, missing: 0, pickable: 0 };
      map.set(key, row);
    }
    row.total += 1;
    const group = oldGroup(b.kind);
    row[group] = (row[group] || 0) + 1;
    if (oldSelectable(b.kind)) row.pickable += 1;
  });
  const mode = oldCatMode();
  const rank = oldCatRank();
  return [...map.values()]
    .filter(row => !q || String(row.name).toLowerCase().includes(q))
    .sort((a, b) => {
      if (mode === 'source') {
        // «بلا قسم» is not a category of the source, so it closes the list
        const ra = a.cat === '' ? Number.MAX_SAFE_INTEGER : (rank.has(String(a.cat))
          ? rank.get(String(a.cat)) : Number.MAX_SAFE_INTEGER - 1);
        const rb = b.cat === '' ? Number.MAX_SAFE_INTEGER : (rank.has(String(b.cat))
          ? rank.get(String(b.cat)) : Number.MAX_SAFE_INTEGER - 1);
        return (ra - rb) || String(a.name).localeCompare(String(b.name), 'ar');
      }
      if (mode === 'name') {
        return String(a.name).localeCompare(String(b.name), 'ar');
      }
      return (b.pickable - a.pickable) || (b.total - a.total)
        || String(a.name).localeCompare(String(b.name), 'ar');
    });
}

// every selectable book of one category, ticked or unticked together
function oldPickCategory(cat, on) {
  const data = state.old && state.old.data;
  if (!data) return;
  (data.books || []).forEach(b => {
    if (!oldSelectable(b.kind)) return;
    const same = (cat === 'ALL') ? true : oldBookCat(b) === String(cat);
    if (!same) return;
    if (on) state.old.sel.add(b.bkid); else state.old.sel.delete(b.bkid);
  });
  oldRender();
}

function oldRenderCats() {
  const box = $('#oldcatlist');
  if (!box) return;
  const data = state.old && state.old.data;
  if (!data) { box.innerHTML = ''; return; }
  const rows = oldCatStats();
  const active = state.old.cat;
  const all = (data.books || []).length;
  const allPickable = (data.books || []).filter(b => oldSelectable(b.kind)).length;
  const total = rows.reduce((n, r) => n + r.total, 0);
  if ($('#oldcatcount')) {
    const hit = (active === null || active === undefined) ? null
      : rows.find(r => String(r.cat) === String(active));
    $('#oldcatcount').textContent = hit ? t('old_filtering', { name: hit.name }) : '';
  }
  const cell = (cat) => {
    const picked = (data.books || []).filter(b => oldSelectable(b.kind)
      && (cat === '*' || oldBookCat(b) === String(cat)));
    const on = picked.length > 0 && picked.every(b => state.old.sel.has(b.bkid));
    return `<input type="checkbox" class="catpick" data-catpick="${esc(String(cat))}"
      title="${esc(t('old_cat_pick'))}" ${on ? 'checked' : ''} ${picked.length ? '' : 'disabled'}>`;
  };
  const line = (label, count, isAll, cat) => `
    <div class="oldcat ${isAll ? 'is-all' : ''}"
         data-cat="${esc(String(cat))}"
         aria-selected="${String(active === undefined ? null : active) === String(cat) ? 'true' : 'false'}">
      ${cell(cat)}
      <span class="catname" dir="auto">${esc(label)}</span>
      <span class="catnum">${isAll ? `<b>${allPickable}</b> / ${all}` : `<b>${count}</b>`}</span>
    </div>`;
  box.innerHTML = line(t('old_cats_all'), allPickable, true, '*')
    + rows.map(r => line(r.name, r.pickable, false, r.cat)).join('')
    + `<div class="small muted" style="padding:8px 8px 0">${esc(t('old_cat_note'))}</div>`;
  box.querySelectorAll('.oldcat').forEach(row => {
    row.onclick = (ev) => {
      if (ev.target && ev.target.classList && ev.target.classList.contains('catpick')) return;
      const raw = row.dataset.cat;
      state.old.cat = raw === '*' ? null
        : (raw !== '' && String(Number(raw)) === raw ? Number(raw) : raw);
      oldRender();
    };
  });
  box.querySelectorAll('input[data-catpick]').forEach(cb => {
    cb.onchange = () => {
      const raw = cb.dataset.catpick;
      oldPickCategory(raw === '*' ? 'ALL'
        : (raw !== '' && String(Number(raw)) === raw ? Number(raw) : raw), cb.checked);
    };
  });
}

async function oldScan(force) {
  const path = ($('#oldpath').value || '').trim();
  if (!path) { toast(t('old_path_ph'), 'err'); return; }
  localStorage.setItem(OLD_PATH_KEY, path);
  if (state.old && state.old.poll) { clearTimeout(state.old.poll); state.old.poll = null; }
  const prevData = (state.old && state.old.data) || null;
  const prevTab = (state.old && state.old.tab) || 'new';
  const prevSel = (state.old && state.old.sel) || new Set();
  const prevCat = state.old ? state.old.cat : null;
  const prevAt = state.old ? state.old.at : null;
  $('#oldscanstate').textContent = t('old_scan_working');
  $('#oldscanbtn').disabled = true;
  if ($('#oldrescanbtn')) $('#oldrescanbtn').disabled = true;
  if ($('#oldscanstopbtn')) {
    $('#oldscanstopbtn').style.display = '';
    $('#oldscanstopbtn').disabled = false;
    $('#oldscanstopbtn').textContent = t('old_stop');
  }
  if ($('#oldcached')) $('#oldcached').textContent = '';
  if ($('#oldscanprog')) $('#oldscanprog').style.display = '';
  if ($('#oldscanbar')) $('#oldscanbar').style.width = '0%';
  if ($('#oldscancounts')) $('#oldscancounts').textContent = t('old_scan_working');
  try {
    // 4.11.11: the editor keeps the answer of the last scan of this library. Asking again
    // costs nothing until «إعادة الفحص» (force) says: read it once more.
    const res = await api('/api/olddb/scan', 'POST', force ? { path, force: true } : { path });
    if (res.cached && res.result) {
      oldScanStop();
      oldScanDone({ result: res.result }, res.at);
      return;
    }
    state.old = { data: prevData, tab: prevTab, sel: prevSel, cat: prevCat, at: prevAt,
                  job: res.job, poll: null, pollErrors: 0 };
    oldPoll();
  } catch (err) {
    oldScanStop();
    toast(String(err.message || err), 'err');
  }
}

// 4.11.11: when the screen opens with a library already in the box, its saved index is shown
// at once — no scan, no waiting. Anything stale (library or master.db changed) is a miss.
async function oldLoadCached() {
  const path = ($('#oldpath') && $('#oldpath').value || '').trim();
  if (!path) return false;
  try {
    const res = await api('/api/olddb/scan', 'POST', { path, cache_only: true });
    if (res && res.cached && res.result) {
      oldScanDone({ result: res.result }, res.at);
      return true;
    }
  } catch (err) { /* a miss is not an error */ }
  return false;
}

function oldScanStop() {
  if (state.old && state.old.poll) { clearTimeout(state.old.poll); state.old.poll = null; }
  $('#oldscanstate').textContent = '';
  $('#oldscanbtn').disabled = false;
  if ($('#oldrescanbtn')) $('#oldrescanbtn').disabled = false;
  if ($('#oldscanstopbtn')) {
    $('#oldscanstopbtn').style.display = 'none';
    $('#oldscanstopbtn').disabled = false;
    $('#oldscanstopbtn').textContent = t('old_stop');
  }
  if ($('#oldscanprog')) $('#oldscanprog').style.display = 'none';
  $('#oldprog').style.display = 'none';
  $('#oldseg').style.display = '';
}

function oldScanDone(job, cachedAt) {
  oldScanStop();
  if (job.cancelled) {
    if (state.old) state.old.job = null;
    $('#oldscanstate').textContent = t('old_scan_cancelled');
    toast(t('old_scan_cancelled'));
    return;
  }
  if (job.error) {
    // 4.11.1: keep the reason on the screen (with the traceback the scan now prints),
    // so it can be read and copied instead of vanishing with a toast.
    const box = $('#oldref');
    if (box) {
      const lines = (job.traceback || []).join('\n');
      box.innerHTML = `<span class="err">${esc(job.error)}</span>`
        + (lines ? `<pre class="oldlog" style="margin-top:8px">${esc(lines)}</pre>` : '');
      box.style.display = '';
    }
    toast(job.error, 'err');
    return;
  }
  const data = job.result;
  state.old = { data, tab: 'new', sel: new Set(), cat: null, job: null, poll: null, pollErrors: 0,
                at: cachedAt || data.cached_at || null };
  $('#poldforce').checked = false;
  $('#poldedit').checked = false;
  $('#poldstate').checked = false;
  $('#oldq').value = '';
  if ($('#oldcatq')) $('#oldcatq').value = '';
  if ($('#oldcached')) {
    const when = cachedAt || (data.cached_at || null);
    $('#oldcached').textContent = when ? t('old_cached_at', { when }) : '';
  }
  if (cachedAt) toast(t('old_cache_hit'));
  oldSelectPolicy();                    // everything new, nothing duplicated
  if (!(data.counts && (data.counts.new || 0) > 0)) {
    toast(t('old_nothing_new'));        // a second run of the same folder
  }
}

function oldRender() {
  const data = state.old && state.old.data;
  if (!data) return;
  const counts = data.counts || {};
  const bare = counts.notext || 0;          // new books whose name a catalogue row carries
  const dupe = (counts.dup_library || 0) + (counts.dup_edition || 0)
    + (counts.dup_state || 0);
  $('#oldsummary').style.display = '';
  $('#oldlists').style.display = '';
  $('#oldrunbox').style.display = '';
  $('#oldwhere').textContent = data.root
    ? `${data.root}  ·  ${data.catalogue || ''}  ·  ${data.books_dir || ''}` : '';

  $('#oldchips').innerHTML = [
    ['', 'old_chip_cat', counts.catalogue],
    ['', 'old_chip_present', counts.present],
    ['is-new', 'old_chip_new', counts.new],
    ['is-dupe', 'old_chip_dupe', dupe],
    ['is-missing', 'old_chip_missing', counts.missing],
  ].concat(bare ? [['is-notext', 'old_chip_notext', bare]] : []).map(([cls, key, n]) =>
    `<span class="oldchip ${cls}"><b>${n || 0}</b> ${esc(t(key))}</span>`).join('');
  const ref = $('#oldref');
  if (ref) {
    if (data.text_books != null && data.text_books >= 0) {
      const key = data.text_source === 'flag' ? 'old_text_source_flag'
        : data.text_source === 'both' ? 'old_text_source_both' : 'old_text_source_structure';
      ref.textContent = t(key, { n: data.text_books });
    } else {
      ref.textContent = '';
    }
  }
  const cats = (data.categories || []).slice(0, 8)
    .map(c => `${esc(c.name)} (${c.books})`).join(' · ');
  $('#oldcats').textContent = cats ? t('old_cats', { list: cats }) : '';

  const inCat = (data.books || []).filter(oldCatFilter);
  const groupOf = (g) => inCat.filter(b => oldGroup(b.kind) === g).length;
  const newN = groupOf('new');
  const missN = groupOf('missing');
  const dupeN = groupOf('dupe');
  $('#oldtabnew').textContent = t('old_tab_new', { n: newN });
  $('#oldtabdupe').textContent = t('old_tab_dupe', { n: dupeN });
  $('#oldtabmiss').textContent = t('old_tab_missing', { n: missN });
  document.querySelectorAll('.oldtabs .btn[data-oldtab]').forEach(b =>
    b.setAttribute('aria-selected', b.dataset.oldtab === state.old.tab ? 'true' : 'false'));

  const rows = oldVisible();
  const shown = rows.slice(0, OLD_PAGE);
  $('#oldtbody').innerHTML = shown.length ? shown.map(b => {
    const kind = OLD_KIND[b.kind] || OLD_KIND.new;
    const kindLabel = b.notext && b.kind === 'new' ? t('old_k_new_notext') : t(kind.key);
    const can = oldSelectable(b.kind);
    const pick = state.old.sel.has(b.bkid);
    let why = '';
    if (b.existing && b.existing.length) {
      const hit = b.existing[0];
      why = t('old_exists', { id: hit.id != null ? hit.id : '—', name: hit.name || '' });
      if (hit.author) why += ' — ' + hit.author;
      if (hit.reason === 'state') why += ' · ' + t('old_why_state');
      else if (hit.has_text === false) why += ' · ' + t('old_why_notext');
      else why += ' · ' + t(hit.same_edition ? 'old_why_same' : 'old_why_other');
    }
    const errWhy = b.prev_error ? t('old_prev_failed', { err: b.prev_error }) : '';
    return `<tr data-bkid="${b.bkid}" class="${oldGroup(b.kind) === 'dupe' ? 'is-dupe'
      : oldGroup(b.kind) === 'missing' ? 'is-missing' : ''}">
        <td class="col-cb"><input type="checkbox" data-pick="${b.bkid}" ${pick ? 'checked' : ''}
             ${can ? '' : 'disabled'}></td>
        <td class="name" dir="auto" title="${esc(b.name)}">${esc(b.name)}
          ${why ? `<br><span class="why">${esc(why)}</span>` : ''}
          ${errWhy ? `<br><span class="why err">${esc(errWhy)}</span>` : ''}</td>
        <td dir="auto">${esc(b.author || '—')}</td>
        <td dir="auto">${esc(b.cat_name || '—')}</td>
        <td class="num">${b.bkid}</td>
        <td class="kind small">${esc(kindLabel)}</td>
      </tr>`;
  }).join('') : `<tr><td colspan="6" class="small muted">`
    + `${esc(state.old.tab === 'new' ? t('old_empty_new') : t('old_empty'))}</td></tr>`;

  $('#oldtbody').querySelectorAll('input[data-pick]').forEach(cb => cb.onchange = () => {
    const id = Number(cb.dataset.pick);
    if (cb.checked) state.old.sel.add(id); else state.old.sel.delete(id);
    oldCounts();
  });
  const head = $('#oldheadcb');
  head.checked = rows.length > 0 && rows.every(b => state.old.sel.has(b.bkid));
  $('#oldmore').textContent = rows.length > OLD_PAGE
    ? t('old_more', { shown: OLD_PAGE, total: rows.length }) : '';
  oldRenderCats();
  oldCounts();
}

function oldCounts() {
  const n = state.old.sel ? state.old.sel.size : 0;
  $('#oldrunstate').textContent = t('old_selected', { n });
  $('#oldrunbtn').disabled = n === 0;
}

async function oldStart() {
  const ids = [...(state.old.sel || [])];
  if (!ids.length) { toast(t('old_run_need'), 'err'); return; }
  if (state.old && state.old.poll) { clearTimeout(state.old.poll); state.old.poll = null; }
  const kinds = new Set((state.old.data.books || [])
    .filter(b => state.old.sel.has(b.bkid)).map(b => b.kind));
  const body = {
    path: $('#oldpath').value.trim(),
    ids,
    expected: ids.length,
    force_duplicates: kinds.has('dup_library'),
    keep_editions: kinds.has('dup_edition'),
    force_state: kinds.has('dup_state'),
    import_notext: (state.old.data.books || [])
      .some(b => b.notext && state.old.sel.has(b.bkid)),
    include_orphans: !!(document.querySelector('#poldorphans') || {}).checked,
  };
  $('#oldrunbtn').disabled = true;
  try {
    const res = await api('/api/olddb/run', 'POST', body);
    state.old.job = res.job;
    state.old.pollErrors = 0;
    $('#oldprog').style.display = '';
    $('#oldseg').style.display = '';
    $('#oldstopbtn').style.display = '';
    $('#oldstopbtn').disabled = false;
    $('#oldstopbtn').textContent = t('old_stop');
    $('#oldrunstate').textContent = t('old_running');
    if (res.backup) toast(t('old_backup', { name: String(res.backup).split(/[\\/]/).pop() }));
    oldPoll();
  } catch (err) {
    $('#oldrunbtn').disabled = state.old.sel.size === 0;
    toast(String(err.message || err), 'err');
  }
}

function oldBars(job, scanning) {
  const total = Math.max(job.total || 0, job.done || 0, 1);
  const pct = v => Math.max(0, Math.min(100, (100 * v) / total)) + '%';
  if (scanning) {
    if ($('#oldscanbar')) $('#oldscanbar').style.width = pct(job.done || 0);
    if ($('#oldscancounts')) {
      $('#oldscancounts').textContent = t('old_scan_progress', { d: job.done || 0, t: job.total || 0 });
    }
    return;
  }
  $('#oldbar1').style.width = pct(job.done || 0);
  $('#oldbar2').style.width = pct(job.written || 0);
  $('#oldbar3').style.width = pct(job.skipped || 0);
  $('#oldbar4').style.width = pct(job.failed || 0);
  $('#oldcounts').textContent = t('old_progress', {
    w: job.written || 0, s: job.skipped || 0, f: job.failed || 0,
    d: job.done || 0, t: job.total || 0
  });
  $('#oldcurrent').textContent = job.current || '';
  const log = $('#oldlog');
  const lines = (job.lines || []).slice(-120);
  log.textContent = lines.join('\n');
  log.style.display = lines.length ? '' : 'none';
  log.scrollTop = log.scrollHeight;
}

async function oldPoll() {
  const job = state.old && state.old.job;
  if (!job) return;
  try {
    const snap = await api('/api/olddb/job?id=' + encodeURIComponent(job.id));
    state.old.pollErrors = 0;
    state.old.job = snap;
    if (snap.kind === 'scan') {
      oldBars(snap, true);
      if (snap.running) { state.old.poll = setTimeout(oldPoll, 700); return; }
      oldScanDone(snap);
      return;
    }
    oldBars(snap);
    if (snap.running) {
      state.old.poll = setTimeout(oldPoll, 800);
      return;
    }
    state.old.poll = null;
    state.old.job = null;
    $('#oldstopbtn').style.display = 'none';
    $('#oldstopbtn').disabled = false;
    $('#oldstopbtn').textContent = t('old_stop');
    state.old.reportPath = snap.report_path || null;          // 4.11.12: the file of this run
    if ($('#oldreportpath')) {
      $('#oldreportpath').textContent = snap.report_path
        ? (snap.report_path + (snap.failed_report_path ? '  |  ' + snap.failed_report_path : ''))
        : '';
    }
    $('#oldrunbtn').disabled = state.old.sel.size === 0;
    $('#oldrunstate').textContent = snap.cancelled ? t('old_cancelled')
      : t('old_done', { w: snap.written || 0, s: snap.skipped || 0, f: snap.failed || 0 });
    if (snap.error) toast(snap.error, 'err');
    else if (snap.cancelled) toast(t('old_cancelled'));
    else toast(t('old_done', { w: snap.written || 0, s: snap.skipped || 0, f: snap.failed || 0 }));
    // the counters in the top bar moved
    try {
      state.info = await api('/api/info');
      renderHeader();
      loadCategories();
    } catch (e) { /* the library screen refreshes itself when it is opened */ }
    await oldReconcileIfLoaded({ afterImport: true, check_all: false });
    await trReconcileIfLoaded({ check_all: true });
  } catch (err) {
    state.old.pollErrors = (state.old.pollErrors || 0) + 1;
    if (state.old.pollErrors < 5 && state.old.job && state.old.job.running) {
      state.old.poll = setTimeout(oldPoll, 1500);
      return;
    }
    state.old.poll = null;
    if (job.kind === 'scan') oldScanStop();
    else {
      $('#oldstopbtn').style.display = 'none';
      $('#oldstopbtn').disabled = false;
      $('#oldstopbtn').textContent = t('old_stop');
      $('#oldrunbtn').disabled = state.old.sel.size === 0;
    }
    toast(String(err.message || err), 'err');
  }
}

async function oldReconcileIfLoaded(opts) {
  if (!state.old || !state.old.data) return;
  const o = opts || {};
  try {
    const prevKinds = new Map((state.old.data.books || []).map(b => [b.bkid, b.kind]));
    const res = await api('/api/olddb/reconcile', 'POST', {
      data: state.old.data,
      check_all: o.check_all !== false,
    });
    if (res && res.result) {
      state.old.data = res.result;
      const books = state.old.data.books || [];
      if (o.afterImport) {
        for (const b of books) {
          if (b.kind === 'dup_state' && prevKinds.get(b.bkid) !== 'dup_state') {
            state.old.sel.delete(b.bkid);
          }
        }
      } else if (o.afterNuke) {
        oldSelectPolicy();
        return;
      } else {
        for (const b of books) {
          if (!oldSelectable(b.kind)) state.old.sel.delete(b.bkid);
        }
      }
      oldRender();
    }
  } catch (e) { /* keep current scan state if reconcile fails */ }
}

async function oldStop() {
  const job = state.old && state.old.job;
  if (!job) return;
  const isScan = job.kind === 'scan';
  const btn = isScan ? $('#oldscanstopbtn') : $('#oldstopbtn');
  if (btn) {
    btn.disabled = true;
    btn.textContent = t('old_stopping');
  }
  if (!isScan) $('#oldrunstate').textContent = t('old_stopping');
  else $('#oldscanstate').textContent = t('old_stopping');
  try {
    await api('/api/olddb/cancel', 'POST', { id: job.id });
  } catch (err) {
    if (btn) {
      btn.disabled = false;
      btn.textContent = t('old_stop');
    }
    toast(String(err.message || err), 'err');
  }
}

$('#oldscanbtn').onclick = () => oldScan(false);
if ($('#oldrescanbtn')) $('#oldrescanbtn').onclick = () => oldScan(true);
if ($('#oldscanstopbtn')) $('#oldscanstopbtn').onclick = oldStop;
if ($('#oldcatq')) $('#oldcatq').oninput = () => oldRenderCats();
if ($('#oldcatsort')) {
  const box = $('#oldcatsort');
  box.value = localStorage.getItem(OLD_CAT_SORT_KEY) || 'source';
  box.dataset.ready = '1';
  box.onchange = () => {
    localStorage.setItem(OLD_CAT_SORT_KEY, box.value);
    oldRenderCats();
  };
}
$('#oldpath').onkeydown = ev => { if (ev.key === 'Enter') oldScan(); };
$('#oldrunbtn').onclick = oldStart;
$('#oldstopbtn').onclick = oldStop;
$('#oldq').oninput = () => oldRender();
['poldforce', 'poldedit', 'poldstate'].forEach(id => {
  const box = document.getElementById(id);
  if (box) box.onchange = oldSelectPolicy;
});
document.querySelectorAll('.oldtabs .btn[data-oldtab]').forEach(b => b.onclick = () => {
  state.old.tab = b.dataset.oldtab;
  oldRender();
});
$('#oldall').onclick = () => {
  oldVisible().filter(b => oldSelectable(b.kind)).forEach(b => state.old.sel.add(b.bkid));
  oldRender();
};
$('#oldnone').onclick = () => {
  oldVisible().forEach(b => state.old.sel.delete(b.bkid));
  oldRender();
};
$('#oldheadcb').onchange = ev => {
  const rows = oldVisible();
  if (ev.target.checked) rows.filter(b => oldSelectable(b.kind)).forEach(b => state.old.sel.add(b.bkid));
  else rows.forEach(b => state.old.sel.delete(b.bkid));
  oldRender();
};

/* ------- 4.11.12: named scan profiles, the report of a run, the wipe (#3–#5) ------- */

async function oldProfilesRefresh(select) {
  const box = $('#oldprofilelist');
  if (!box) return;
  try {
    const res = await api('/api/olddb/profiles');
    const list = res.profiles || [];
    const keep = select !== undefined ? select : box.value;
    box.innerHTML = `<option value="">${esc(t('prof_none'))}</option>`
      + list.map(p => `<option value="${esc(p.name)}">${esc(p.name)} — ${p.books} `
        + `${esc(t('books'))}${p.at ? ' · ' + esc(p.at) : ''}</option>`).join('');
    if (keep && list.some(p => p.name === keep)) box.value = keep;
    if ($('#oldprofilestate')) {
      $('#oldprofilestate').textContent = list.length ? '' : t('prof_empty');
    }
  } catch (err) {
    if ($('#oldprofilestate')) $('#oldprofilestate').textContent = String(err.message || err);
  }
}

async function oldProfileLoad() {
  const name = $('#oldprofilelist').value;
  if (!name) { toast(t('prof_pick'), 'err'); return; }
  try {
    const res = await api('/api/olddb/profile?name=' + encodeURIComponent(name));
    if (!res || !res.result) throw new Error(t('prof_bad'));
    if (res.path && $('#oldpath')) {
      $('#oldpath').value = res.path;
      localStorage.setItem(OLD_PATH_KEY, res.path);
    }
    oldScanDone({ result: res.result }, res.at);
    toast(t('prof_loaded', { name, when: res.at || '' }));
  } catch (err) {
    toast(String(err.message || err), 'err');
  }
}

async function oldProfileSave() {
  const data = state.old && state.old.data;
  if (!data) { toast(t('prof_scan_first'), 'err'); return; }
  const guess = (($('#oldpath').value || '').trim().split(/[\\/]/).filter(Boolean).pop()) || '';
  const name = (window.prompt(t('prof_name_ph'), guess) || '').trim();
  if (!name) return;
  try {
    const res = await api('/api/olddb/profile', 'POST', {
      action: 'save', name, path: $('#oldpath').value.trim(), data });
    toast(t('prof_saved', { name: (res.result && res.result.name) || name }));
    oldProfilesRefresh((res.result && res.result.name) || name);
  } catch (err) {
    toast(String(err.message || err), 'err');
  }
}

async function oldProfileDelete() {
  const name = $('#oldprofilelist').value;
  if (!name) { toast(t('prof_pick'), 'err'); return; }
  if (!window.confirm(t('prof_del_ask', { name }))) return;
  try {
    await api('/api/olddb/profile', 'POST', { action: 'delete', name });
    toast(t('prof_deleted', { name }));
    oldProfilesRefresh('');
  } catch (err) {
    toast(String(err.message || err), 'err');
  }
}

async function oldShowReport() {
  const path = state.old && state.old.reportPath;
  const box = $('#oldreport');
  if (!box) return;
  try {
    let name = '';
    if (path) name = String(path).split(/[\\/]/).pop();
    if (!name) {
      const res = await api('/api/olddb/reports');
      const first = (res.reports || [])[0];
      if (!first) { box.textContent = t('rep_none'); return; }
      name = first.name;
    }
    const data = await api('/api/olddb/report?name=' + encodeURIComponent(name));
    box.textContent = data.text || '';
    box.style.display = 'block';
  } catch (err) {
    box.textContent = String(err.message || err);
    box.style.display = 'block';
  }
}

async function authRepair(dry) {
  const out = $('#authrepairout');
  if ($('#authrepairstate')) $('#authrepairstate').textContent = t('fix_working');
  try {
    const mode = ($('#authrepairmode') && $('#authrepairmode').value) || 'neighbor';
    const res = await api('/api/authors/repair', 'POST', { dry, mode });
    const r = res.result || {};
    if ($('#authrepairstate')) {
      $('#authrepairstate').textContent = t(dry ? 'fix_dry_done' : 'fix_done',
        { n: r.total || 0 });
    }
    if (out) {
      const lines = [];
      lines.push(t('fix_line_total', { n: r.missing || 0, top: r.top_alpha || 0 }));
      lines.push(t('fix_line_change', { n: r.total || 0, all: r.authors || 0 }));
      lines.push(t('fix_line_links', { n: r.no_link || 0 }));
      (r.sample || []).forEach(row => lines.push(`  ${row.author_id}  →  ${row.alpha}  ${row.name}`));
      if (r.index) {
        lines.push(t(r.index.ok === false ? 'fix_index_noted' : 'fix_index_auto',
                     { n: r.index.added || 0 }));
      }
      out.textContent = lines.join('\n');
      out.style.display = 'block';
    }
  } catch (err) {
    if (out) { out.textContent = String(err.message || err); out.style.display = 'block'; }
  }
}

// 4.11.13: the author browser of the app is fed by database/store/author, an index the
// shipped importer never writes — so a new author was in the database and absent from the
// browser. This adds the missing cards, and reads the index back to prove it.
async function authIndexSync(dry) {
  const out = $('#authindexout');
  if ($('#authindexstate')) $('#authindexstate').textContent = t('fix_working');
  try {
    const res = await api('/api/authors/index-sync', 'POST', { dry });
    const r = res.result || {};
    if ($('#authindexstate')) {
      $('#authindexstate').textContent = r.ok === false
        ? t('fix_index_failed')
        : t(dry ? 'fix_index_dry_done' : 'fix_index_done',
            { n: dry ? (r.missing || 0) : (r.added || 0) });
    }
    if (out) {
      const lines = [
        t('fix_index_line_docs', { docs: r.docs || 0, authors: r.authors || 0 }),
        t('fix_index_line_missing', { n: r.missing || 0 }),
      ];
      if (!dry && r.added) {
        lines.push(t('fix_index_line_added', { n: r.added }));
        if (r.docs_after !== undefined) {
          lines.push(t('fix_index_line_after', { docs: r.docs_after || 0,
                                                 n: r.missing_after === undefined ? '?' : r.missing_after }));
        }
      }
      if (r.backup) lines.push(t('fix_index_line_backup', { path: r.backup }));
      if (r.reason === 'index_locked') lines.push(t('fix_index_locked'));
      else if (r.detail) lines.push(r.detail);
      (r.sample || []).forEach(row => lines.push('  ' + row.author_id + '  ' + row.card));
      out.textContent = lines.join('\n');
      out.style.display = 'block';
    }
  } catch (err) {
    if (out) { out.textContent = String(err.message || err); out.style.display = 'block'; }
  }
}

/* 4.11.14: one implementation, two doors — the card at the end of «القديمة» (prefix "nuke")
   and the dialog the library tab opens (prefix "nuke2"). Same endpoint, same backup, same
   report; neither door can do anything the other cannot. */
async function libraryNuke(prefix) {
  const p = '#' + (prefix || 'nuke');
  const confirm = ($(p + 'confirm').value || '').trim();
  const keep = ($(p + 'cat').value || '').trim();
  if (!window.confirm(t('nuke_ask', { cat: keep || '—' }))) return;
  if ($(p + 'state')) $(p + 'state').textContent = t('nuke_working');
  try {
    const res = await api('/api/library/nuke', 'POST', { confirm, keep_category: keep });
    const r = res.result || {};
    const outcome = r.warnings && r.warnings.length ? t('nuke_partial', {warnings: r.warnings.join('; ')}) : t('nuke_done');
    if ($(p + 'state')) $(p + 'state').textContent = outcome;
    if ($(p + 'out')) {
      $(p + 'out').textContent = [
        t('nuke_out_books', { n: (r.deleted || {}).book || 0 }),
        t('nuke_out_authors', { n: (r.deleted || {}).author || 0 }),
        t('nuke_out_cats', { n: (r.deleted || {}).category || 0 }),
        t('nuke_out_files', { n: r.files || 0, mb: r.freed_mb || 0 }),
        r.backup ? t('nuke_out_backup', { name: r.backup }) : '',
        r.report ? t('nuke_out_report', { path: r.report }) : '',
        r.warnings && r.warnings.length ? t('nuke_partial', {warnings: r.warnings.join('; ')}) : '',
      ].filter(Boolean).join('\n');
      $(p + 'out').style.display = 'block';
    }
    $(p + 'confirm').value = '';
    try {
      state.info = await api('/api/info');
      renderHeader();
      loadCategories();
    } catch (e) { /* the library screen refreshes itself */ }
    if (state.old && state.old.data) {
      await oldReconcileIfLoaded({ afterNuke: true, check_all: true });
    } else {
      state.old = { data: null, tab: 'new', sel: new Set(), cat: null, job: null, poll: null };
      if ($('#oldlists')) $('#oldlists').style.display = 'none';
      if ($('#oldsummary')) $('#oldsummary').style.display = 'none';
    }
    if (state.tr && state.tr.data) {
      await trReconcileIfLoaded({ afterNuke: true, check_all: true });
    } else {
      state.tr = { data: null, tab: 'new', sel: new Set(), cat: null, job: null, poll: null };
      if ($('#trlists')) $('#trlists').style.display = 'none';
      if ($('#trsummary')) $('#trsummary').style.display = 'none';
      if ($('#trrunbox')) $('#trrunbox').style.display = 'none';
    }
    state.selection.clear();
    state.book = null;
    showCard(false);
    $('#fcat').value = 'all';
    try { await loadCategories(); await loadBooks(0); } catch (e) { /* the pane decides */ }
    toast(outcome, r.warnings && r.warnings.length ? 'err' : undefined);
  } catch (err) {
    if ($(p + 'state')) $(p + 'state').textContent = '';
    if ($(p + 'out')) { $(p + 'out').textContent = String(err.message || err); $(p + 'out').style.display = 'block'; }
    toast(String(err.message || err), 'err');
  }
}

if ($('#oldprofilelist')) {
  $('#oldprofilelist').onchange = () => { /* the load button does the work */ };
  $('#oldprofileload').onclick = oldProfileLoad;
  $('#oldprofilesave').onclick = oldProfileSave;
  $('#oldprofiledel').onclick = oldProfileDelete;
  oldProfilesRefresh('');
  // a profile is also loaded by picking it and pressing Enter in the path box? no: the list is
  // enough — one button, one click
}
if ($('#oldreportbtn')) $('#oldreportbtn').onclick = oldShowReport;
if ($('#authrepair')) $('#authrepair').onclick = () => authRepair(false);
if ($('#authrepairdry')) $('#authrepairdry').onclick = () => authRepair(true);
if ($('#authindex')) $('#authindex').onclick = () => authIndexSync(false);
if ($('#authindexdry')) $('#authindexdry').onclick = () => authIndexSync(true);

async function sbookSync(dry, stateSel, outSel) {
  const st = $(stateSel || '#sbooksyncstate');
  const out = outSel ? $(outSel) : $('#sbooksyncout');
  if (st) st.textContent = t('fix_working');
  try {
    const res = await api('/api/books/sbook-sync', 'POST', { dry });
    const r = res.result || {};
    if (st) {
      st.textContent = r.ok === false
        ? t('fix_sbook_failed')
        : t(dry ? 'fix_sbook_dry_done' : 'fix_sbook_done', {
            n: dry ? (r.ondisk || 0) : (r.updated || 0),
            s: r.seconds || 0,
          });
    }
    if (out) {
      const lines = [r.detail || ''];
      if (r.backup) lines.push(t('fix_index_line_backup', { path: r.backup }));
      if (r.docs_before !== undefined || r.docs_after !== undefined) {
        lines.push(`s_book docs: ${r.docs_before ?? '?'} -> ${r.docs_after ?? '?'} (updated=${r.updated || 0})`);
      }
      out.textContent = lines.filter(Boolean).join('\n');
      out.style.display = 'block';
    }
    toast(r.ok === false ? (r.detail || t('fix_sbook_failed')) : st.textContent,
          r.ok === false ? 'err' : 'ok');
  } catch (err) {
    if (st) st.textContent = t('fix_sbook_failed');
    if (out) { out.textContent = String(err.message || err); out.style.display = 'block'; }
    toast(String(err.message || err), 'err');
  }
}
if ($('#sbooksync')) $('#sbooksync').onclick = () => sbookSync(false, '#sbooksyncstate', '#sbooksyncout');
if ($('#sbooksyncdry')) $('#sbooksyncdry').onclick = () => sbookSync(true, '#sbooksyncstate', '#sbooksyncout');
if ($('#sbooksync2')) $('#sbooksync2').onclick = () => sbookSync(false, '#sbooksync2state', null);
if ($('#nukebtn')) $('#nukebtn').onclick = () => libraryNuke('nuke');
if ($('#nukeopen')) $('#nukeopen').onclick = () => {
  if ($('#nukedlg')) $('#nukedlg').style.display = 'flex';
  if ($('#nuke2confirm')) { $('#nuke2confirm').value = ''; $('#nuke2confirm').focus(); }
};
if ($('#nuke2btn')) $('#nuke2btn').onclick = () => libraryNuke('nuke2');
if ($('#nukex')) $('#nukex').onclick = () => { $('#nukedlg').style.display = 'none'; };
if ($('#nukecancel')) $('#nukecancel').onclick = () => { $('#nukedlg').style.display = 'none'; };

/* --------------------------- 4.11: transfer from another library --------- */
const TR_KIND = {
  new:         { key: 'tr_k_new',     group: 'new' },
  dup_library: { key: 'tr_k_dupe',    group: 'dupe' },
  dup_edition: { key: 'tr_k_edition', group: 'dupe' },
  dup_state:   { key: 'tr_k_state',   group: 'dupe' },
  notext:      { key: 'tr_k_notext',  group: 'notext' },
};
const TR_PATH_KEY = 'shamela-editor-transfer-from';
const TR_CAT_SORT_KEY = 'shamela.tr.catsort';
const TR_PAGE = 300;

function trGroup(kind) { return (TR_KIND[kind] || TR_KIND.new).group; }

function trBookCat(book) {
  const cat = book.cat;
  if (cat === null || cat === undefined || cat === '' || Number(cat) === 0) return '';
  return String(cat);
}

function trCatFilter(book) {
  const cat = state.tr && state.tr.cat;
  if (cat === null || cat === undefined) return true;
  return trBookCat(book) === String(cat);
}

function trSelectable(kind) {
  return kind !== 'notext';
}

function trPolicyIds() {
  const data = state.tr && state.tr.data;
  if (!data) return [];
  const force = $('#ptrforce') && $('#ptrforce').checked;
  const edit = $('#ptredit') && $('#ptredit').checked;
  const taken = $('#ptrstate') && $('#ptrstate').checked;
  return (data.books || []).filter(b => {
    if (b.kind === 'new') return true;
    if (b.kind === 'dup_library') return !!force;
    if (b.kind === 'dup_edition') return !!edit;
    if (b.kind === 'dup_state') return !!taken;
    return false;
  }).map(b => b.id);
}

function trSelectPolicy() {
  if (!state.tr) state.tr = { data: null, tab: 'new', sel: new Set(), cat: null, job: null, poll: null };
  state.tr.sel = new Set(trPolicyIds());
  trRender();
}

function trCatMode() {
  const box = $('#trcatsort');
  const stored = localStorage.getItem(TR_CAT_SORT_KEY);
  if (box && box.dataset.ready) return box.value;
  return stored || 'source';
}

function trCatRank() {
  const data = state.tr && state.tr.data;
  const map = new Map();
  ((data && data.cat_order) || []).forEach((row, index) => {
    if (row && row.old_id !== null && row.old_id !== undefined) {
      map.set(String(row.old_id), index);
    }
  });
  return map;
}

function trCatStats() {
  const data = state.tr && state.tr.data;
  if (!data) return [];
  const q = ($('#trcatq') && $('#trcatq').value || '').trim().toLowerCase();
  const map = new Map();
  (data.books || []).forEach(b => {
    const key = trBookCat(b);
    let row = map.get(key);
    if (!row) {
      row = { cat: key === '' ? '' : b.cat,
              name: (key === '' ? '' : (b.cat_name || '')) || (key === ''
                ? t('old_cat_none') : (b.cat_name || '—')),
              total: 0, pickable: 0 };
      map.set(key, row);
    }
    row.total += 1;
    if (trSelectable(b.kind)) row.pickable += 1;
  });
  const mode = trCatMode();
  const rank = trCatRank();
  return [...map.values()]
    .filter(row => !q || String(row.name).toLowerCase().includes(q))
    .sort((a, b) => {
      if (mode === 'source') {
        const ra = a.cat === '' ? Number.MAX_SAFE_INTEGER : (rank.has(String(a.cat))
          ? rank.get(String(a.cat)) : Number.MAX_SAFE_INTEGER - 1);
        const rb = b.cat === '' ? Number.MAX_SAFE_INTEGER : (rank.has(String(b.cat))
          ? rank.get(String(b.cat)) : Number.MAX_SAFE_INTEGER - 1);
        return (ra - rb) || String(a.name).localeCompare(String(b.name), 'ar');
      }
      if (mode === 'name') {
        return String(a.name).localeCompare(String(b.name), 'ar');
      }
      return (b.pickable - a.pickable) || (b.total - a.total)
        || String(a.name).localeCompare(String(b.name), 'ar');
    });
}

function trPickCategory(cat, on) {
  const data = state.tr && state.tr.data;
  if (!data) return;
  (data.books || []).forEach(b => {
    if (!trSelectable(b.kind)) return;
    if (!(cat === 'ALL' || trBookCat(b) === String(cat))) return;
    if (on) state.tr.sel.add(b.id); else state.tr.sel.delete(b.id);
  });
  trRender();
}

function trRenderCats() {
  const box = $('#trcatlist');
  if (!box) return;
  const data = state.tr && state.tr.data;
  if (!data) { box.innerHTML = ''; return; }
  const rows = trCatStats();
  const active = state.tr.cat;
  const all = (data.books || []).length;
  const allPickable = (data.books || []).filter(b => trSelectable(b.kind)).length;
  const hit = (active === null || active === undefined) ? null
    : rows.find(r => String(r.cat) === String(active));
  if ($('#trcatcount')) {
    $('#trcatcount').textContent = hit ? t('old_filtering', { name: hit.name }) : '';
  }
  const cell = (cat) => {
    const picked = (data.books || []).filter(b => trSelectable(b.kind)
      && (cat === '*' || trBookCat(b) === String(cat)));
    const on = picked.length > 0 && picked.every(b => state.tr.sel.has(b.id));
    return `<input type="checkbox" class="catpick" data-catpick="${esc(String(cat))}"
      title="${esc(t('old_cat_pick'))}" ${on ? 'checked' : ''} ${picked.length ? '' : 'disabled'}>`;
  };
  const line = (label, count, isAll, cat) => `
    <div class="oldcat ${isAll ? 'is-all' : ''}" data-cat="${esc(String(cat))}"
         aria-selected="${String(active === undefined ? null : active) === String(cat) ? 'true' : 'false'}">
      ${cell(cat)}
      <span class="catname" dir="auto">${esc(label)}</span>
      <span class="catnum">${isAll ? `<b>${allPickable}</b> / ${all}` : `<b>${count}</b>`}</span>
    </div>`;
  box.innerHTML = line(t('old_cats_all'), allPickable, true, '*')
    + rows.map(r => line(r.name, r.pickable, false, r.cat)).join('')
    + `<div class="small muted" style="padding:8px 8px 0">${esc(t('old_cat_note'))}</div>`;
  box.querySelectorAll('.oldcat').forEach(row => {
    row.onclick = (ev) => {
      if (ev.target && ev.target.classList && ev.target.classList.contains('catpick')) return;
      const raw = row.dataset.cat;
      state.tr.cat = raw === '*' ? null
        : (raw !== '' && String(Number(raw)) === raw ? Number(raw) : raw);
      trRender();
    };
  });
  box.querySelectorAll('input[data-catpick]').forEach(cb => {
    cb.onchange = () => {
      const raw = cb.dataset.catpick;
      trPickCategory(raw === '*' ? 'ALL'
        : (raw !== '' && String(Number(raw)) === raw ? Number(raw) : raw), cb.checked);
    };
  });
}

function trVisible() {
  const data = state.tr && state.tr.data;
  if (!data) return [];
  const q = ($('#trq').value || '').trim().toLowerCase();
  return (data.books || []).filter(b => {
    if (trGroup(b.kind) !== state.tr.tab) return false;
    if (!trCatFilter(b)) return false;
    if (!q) return true;
    return (b.name || '').toLowerCase().includes(q)
      || (b.author || '').toLowerCase().includes(q)
      || String(b.id) === q;
  });
}

function initTransfer() {
  if (!state.tr) state.tr = { data: null, tab: 'new', sel: new Set(), cat: null, job: null, poll: null };
  if (!$('#trpath').value) $('#trpath').value = localStorage.getItem(TR_PATH_KEY) || '';
  trRender();
  if (!state.tr.data) trLoadCached();
}

async function trLoadCached() {
  const from = ($('#trpath') && $('#trpath').value || '').trim();
  if (!from) return false;
  try {
    const res = await api('/api/transfer/scan', 'POST', { from, cache_only: true });
    if (res && res.cached && res.result) {
      trScanDone({ result: res.result }, res.at);
      return true;
    }
  } catch (err) { /* a miss is not an error */ }
  return false;
}

async function trScan(force) {
  const from = ($('#trpath').value || '').trim();
  if (!from) { toast(t('tr_path_ph'), 'err'); return; }
  localStorage.setItem(TR_PATH_KEY, from);
  if (state.tr && state.tr.poll) { clearTimeout(state.tr.poll); state.tr.poll = null; }
  const prevData = (state.tr && state.tr.data) || null;
  const prevTab = (state.tr && state.tr.tab) || 'new';
  const prevSel = (state.tr && state.tr.sel) || new Set();
  const prevCat = state.tr ? state.tr.cat : null;
  const prevAt = state.tr ? state.tr.at : null;
  $('#trscanstate').textContent = t('old_scan_working');
  $('#trscanbtn').disabled = true;
  if ($('#trrescanbtn')) $('#trrescanbtn').disabled = true;
  if ($('#trscanstopbtn')) {
    $('#trscanstopbtn').style.display = '';
    $('#trscanstopbtn').disabled = false;
    $('#trscanstopbtn').textContent = t('old_stop');
  }
  if ($('#trcached')) $('#trcached').textContent = '';
  if ($('#trscanprog')) $('#trscanprog').style.display = '';
  if ($('#trscanbar')) $('#trscanbar').style.width = '0%';
  if ($('#trscancounts')) $('#trscancounts').textContent = t('old_scan_working');
  try {
    const res = await api('/api/transfer/scan', 'POST', force ? { from, force: true } : { from });
    if (res.cached && res.result) {
      trScanStop();
      trScanDone({ result: res.result }, res.at);
      return;
    }
    state.tr = { data: prevData, tab: prevTab, sel: prevSel, cat: prevCat, at: prevAt,
                 job: res.job, poll: null, pollErrors: 0 };
    trPoll();
  } catch (err) {
    trScanStop();
    toast(String(err.message || err), 'err');
  }
}

function trScanStop() {
  if (state.tr && state.tr.poll) { clearTimeout(state.tr.poll); state.tr.poll = null; }
  $('#trscanstate').textContent = '';
  $('#trscanbtn').disabled = false;
  if ($('#trrescanbtn')) $('#trrescanbtn').disabled = false;
  if ($('#trscanstopbtn')) {
    $('#trscanstopbtn').style.display = 'none';
    $('#trscanstopbtn').disabled = false;
    $('#trscanstopbtn').textContent = t('old_stop');
  }
  if ($('#trscanprog')) $('#trscanprog').style.display = 'none';
  $('#trprog').style.display = 'none';
  $('#trseg').style.display = '';
}

function trScanDone(job, cachedAt) {
  trScanStop();
  if (job.cancelled) {
    if (state.tr) state.tr.job = null;
    $('#trscanstate').textContent = t('old_scan_cancelled');
    toast(t('old_scan_cancelled'));
    return;
  }
  if (job.error) {
    const box = $('#trref');
    if (box) {
      const lines = (job.traceback || []).join('\n');
      box.innerHTML = `<span class="err">${esc(job.error)}</span>`
        + (lines ? `<pre class="oldlog" style="margin-top:8px">${esc(lines)}</pre>` : '');
      box.style.display = '';
    }
    toast(job.error, 'err');
    return;
  }
  const data = job.result;
  state.tr = { data, tab: 'new', sel: new Set(), cat: null, job: null, poll: null, pollErrors: 0,
               at: cachedAt || data.cached_at || null };
  if ($('#ptrforce')) $('#ptrforce').checked = false;
  if ($('#ptredit')) $('#ptredit').checked = false;
  if ($('#ptrstate')) $('#ptrstate').checked = false;
  $('#trq').value = '';
  if ($('#trcatq')) $('#trcatq').value = '';
  if ($('#trcached')) {
    const when = cachedAt || (data.cached_at || null);
    $('#trcached').textContent = when ? t('old_cached_at', { when }) : '';
  }
  if (cachedAt) toast(t('old_cache_hit'));
  trSelectPolicy();
  if (!(data.counts && data.counts.new)) toast(t('tr_nothing_new'));
}

function trRender() {
  const data = state.tr && state.tr.data;
  if (!data) return;
  const c = data.counts || {};
  const dupe = (c.dup_library || 0) + (c.dup_edition || 0) + (c.dup_state || 0);
  $('#trsummary').style.display = '';
  $('#trlists').style.display = '';
  $('#trrunbox').style.display = '';
  $('#trwhere').textContent = data.from ? `${data.from}  ·  ${data.from_master || ''}` : '';
  if ($('#trref')) $('#trref').textContent = '';

  $('#trchips').innerHTML = [
    ['', 'tr_chip_from', c.from],
    ['', 'tr_chip_text', c.with_text],
    ['is-new', 'tr_chip_new', c.new],
    ['is-dupe', 'tr_chip_dupe', dupe],
    ['is-missing', 'tr_chip_notext', c.notext],
    ['', 'tr_chip_in_a', c.already_in_a],
  ].map(([cls, key, n]) => `<span class="oldchip ${cls}"><b>${n || 0}</b> ${esc(t(key))}</span>`).join('');
  $('#trcats').textContent = (data.categories || []).slice(0, 8)
    .map(x => `${x.name} (${x.books})`).join(' · ');

  const inCat = (data.books || []).filter(trCatFilter);
  const groupOf = (g) => inCat.filter(b => trGroup(b.kind) === g).length;
  $('#trtabnew').textContent = t('tr_tab_new', { n: groupOf('new') });
  $('#trtabdupe').textContent = t('old_tab_dupe', { n: groupOf('dupe') });
  $('#trtabmiss').textContent = t('tr_tab_notext', { n: groupOf('notext') });
  document.querySelectorAll('.oldtabs .btn[data-trtab]').forEach(b =>
    b.setAttribute('aria-selected', b.dataset.trtab === state.tr.tab ? 'true' : 'false'));

  const rows = trVisible();
  const shown = rows.slice(0, TR_PAGE);
  $('#trtbody').innerHTML = shown.length ? shown.map(b => {
    const kind = TR_KIND[b.kind] || TR_KIND.new;
    const pick = state.tr.sel.has(b.id);
    const can = trSelectable(b.kind);
    let why = '';
    if (b.existing && b.existing.length) {
      const hit = b.existing[0];
      why = t('old_exists', { id: hit.id != null ? hit.id : '—', name: hit.name || '' });
      if (hit.author) why += ' — ' + hit.author;
      if (hit.reason === 'state') why += ' · ' + t('old_why_state');
      else if (hit.text === false) why += ' · ' + t('old_why_notext');
      else why += ' · ' + t(hit.same_edition ? 'old_why_same' : 'old_why_other');
    }
    const errWhy = b.prev_error ? t('old_prev_failed', { err: b.prev_error }) : '';
    return `<tr data-id="${b.id}" class="${trGroup(b.kind) === 'dupe' ? 'is-dupe'
      : trGroup(b.kind) === 'notext' ? 'is-missing' : ''}">
        <td class="col-cb"><input type="checkbox" data-pick="${b.id}" ${pick ? 'checked' : ''}
             ${can ? '' : 'disabled'}></td>
        <td class="name" dir="auto" title="${esc(b.name)}">${esc(b.name)}
          ${why ? `<br><span class="why">${esc(why)}</span>` : ''}
          ${errWhy ? `<br><span class="why err">${esc(errWhy)}</span>` : ''}</td>
        <td dir="auto">${esc(b.author || '—')}</td>
        <td dir="auto">${esc(b.cat_name || '—')}</td>
        <td class="num">${b.id}</td>
        <td class="kind small">${esc(t(kind.key))}</td>
      </tr>`;
  }).join('') : `<tr><td colspan="6" class="small muted">${esc(t('tr_empty'))}</td></tr>`;

  $('#trtbody').querySelectorAll('input[data-pick]').forEach(cb => cb.onchange = () => {
    const id = Number(cb.dataset.pick);
    if (cb.checked) state.tr.sel.add(id); else state.tr.sel.delete(id);
    trCounts();
  });
  $('#trheadcb').checked = rows.length > 0 && rows.every(b => state.tr.sel.has(b.id));
  $('#trmore').textContent = rows.length > TR_PAGE
    ? t('old_more', { shown: TR_PAGE, total: rows.length }) : '';
  trRenderCats();
  trCounts();
}

function trCounts() {
  const n = state.tr && state.tr.sel ? state.tr.sel.size : 0;
  $('#trrunstate').textContent = t('old_selected', { n });
  $('#trrunbtn').disabled = n === 0;
}

async function trStart() {
  const ids = [...(state.tr.sel || [])];
  if (!ids.length) { toast(t('old_run_need'), 'err'); return; }
  if (state.tr && state.tr.poll) { clearTimeout(state.tr.poll); state.tr.poll = null; }
  const from = $('#trpath').value.trim();
  const kinds = new Set((state.tr.data.books || [])
    .filter(b => state.tr.sel.has(b.id)).map(b => b.kind));
  $('#trrunbtn').disabled = true;
  try {
    const res = await api('/api/transfer/run', 'POST', {
      from, ids, expected: ids.length,
      category: $('#trcat').value || null,
      keep_hidden: $('#trhidden').checked,
      force_duplicates: kinds.has('dup_library'),
      keep_editions: kinds.has('dup_edition'),
      force_state: kinds.has('dup_state'),
      import_notext: (state.tr.data.books || [])
        .some(b => b.notext_row && state.tr.sel.has(b.id)),
    });
    state.tr.job = res.job;
    state.tr.pollErrors = 0;
    $('#trprog').style.display = '';
    $('#trseg').style.display = '';
    $('#trstopbtn').style.display = '';
    $('#trstopbtn').disabled = false;
    $('#trstopbtn').textContent = t('old_stop');
    $('#trrunstate').textContent = t('old_running');
    if (res.backup) toast(t('old_backup', { name: String(res.backup).split(/[\\/]/).pop() }));
    trPoll();
  } catch (err) {
    $('#trrunbtn').disabled = state.tr.sel.size === 0;
    toast(String(err.message || err), 'err');
  }
}

function trBars(job, scanning) {
  const total = Math.max(job.total || 0, job.done || 0, 1);
  const pct = v => Math.max(0, Math.min(100, (100 * v) / total)) + '%';
  if (scanning) {
    if ($('#trscanbar')) $('#trscanbar').style.width = pct(job.done || 0);
    if ($('#trscancounts')) {
      $('#trscancounts').textContent = t('old_scan_progress', { d: job.done || 0, t: job.total || 0 });
    }
    return;
  }
  $('#trbar1').style.width = pct(job.done || 0);
  $('#trbar2').style.width = pct(job.written || 0);
  if ($('#trbar3')) $('#trbar3').style.width = pct(job.skipped || 0);
  $('#trbar4').style.width = pct(job.failed || 0);
  $('#trcounts').textContent = t('tr_progress', {
    w: job.written || 0, s: job.skipped || 0, f: job.failed || 0,
    d: job.done || 0, t: job.total || 0
  });
  $('#trcurrent').textContent = job.current || '';
  const log = $('#trlog');
  const lines = (job.lines || []).slice(-120);
  log.textContent = lines.join('\n');
  log.style.display = lines.length ? '' : 'none';
  log.scrollTop = log.scrollHeight;
}

async function trPoll() {
  const job = state.tr && state.tr.job;
  if (!job) return;
  try {
    const snap = await api('/api/olddb/job?id=' + encodeURIComponent(job.id));
    state.tr.pollErrors = 0;
    state.tr.job = snap;
    if (snap.kind === 'transferscan') {
      trBars(snap, true);
      if (snap.running) { state.tr.poll = setTimeout(trPoll, 700); return; }
      trScanDone(snap);
      return;
    }
    trBars(snap);
    if (snap.running) { state.tr.poll = setTimeout(trPoll, 800); return; }
    state.tr.poll = null;
    state.tr.job = null;
    $('#trstopbtn').style.display = 'none';
    $('#trstopbtn').disabled = false;
    $('#trstopbtn').textContent = t('old_stop');
    state.tr.reportPath = snap.report_path || null;
    if ($('#trreportpath')) {
      $('#trreportpath').textContent = snap.report_path
        ? (snap.report_path + (snap.failed_report_path ? '  |  ' + snap.failed_report_path : ''))
        : '';
    }
    $('#trrunbtn').disabled = state.tr.sel.size === 0;
    $('#trrunstate').textContent = snap.cancelled ? t('old_cancelled')
      : t('tr_done', { w: snap.written || 0, s: snap.skipped || 0, f: snap.failed || 0 });
    if (snap.error) toast(snap.error, 'err');
    else if (snap.cancelled) toast(t('old_cancelled'));
    else toast(t('tr_done', { w: snap.written || 0, s: snap.skipped || 0, f: snap.failed || 0 }));
    try {
      state.info = await api('/api/info');
      renderHeader();
      loadCategories();
      trFillCategories();
    } catch (e) { /* the library screen refreshes itself */ }
    await trReconcileIfLoaded({ afterTransfer: true, check_all: false });
    await oldReconcileIfLoaded({ check_all: true });
  } catch (err) {
    state.tr.pollErrors = (state.tr.pollErrors || 0) + 1;
    if (state.tr.pollErrors < 5 && state.tr.job && state.tr.job.running) {
      state.tr.poll = setTimeout(trPoll, 1500);
      return;
    }
    state.tr.poll = null;
    if (job.kind === 'transferscan') trScanStop();
    else {
      $('#trstopbtn').style.display = 'none';
      $('#trstopbtn').disabled = false;
      $('#trstopbtn').textContent = t('old_stop');
      $('#trrunbtn').disabled = state.tr.sel.size === 0;
    }
    toast(String(err.message || err), 'err');
  }
}

async function trReconcileIfLoaded(opts) {
  if (!state.tr || !state.tr.data) return;
  const o = opts || {};
  try {
    const prevKinds = new Map((state.tr.data.books || []).map(b => [b.id, b.kind]));
    const res = await api('/api/transfer/reconcile', 'POST', {
      data: state.tr.data,
      check_all: o.check_all !== false,
    });
    if (res && res.result) {
      state.tr.data = res.result;
      const books = state.tr.data.books || [];
      if (o.afterTransfer) {
        for (const b of books) {
          if (b.kind === 'dup_state' && prevKinds.get(b.id) !== 'dup_state') {
            state.tr.sel.delete(b.id);
          }
        }
      } else if (o.afterNuke) {
        trSelectPolicy();
        return;
      } else {
        for (const b of books) {
          if (!trSelectable(b.kind)) state.tr.sel.delete(b.id);
        }
      }
      trRender();
    }
  } catch (e) { /* keep current scan state if reconcile fails */ }
}

async function trStop() {
  const job = state.tr && state.tr.job;
  if (!job) return;
  const isScan = job.kind === 'transferscan';
  const btn = isScan ? $('#trscanstopbtn') : $('#trstopbtn');
  if (btn) {
    btn.disabled = true;
    btn.textContent = t('old_stopping');
  }
  if (!isScan) $('#trrunstate').textContent = t('old_stopping');
  else $('#trscanstate').textContent = t('old_stopping');
  try { await api('/api/transfer/cancel', 'POST', { id: job.id }); }
  catch (err) {
    if (btn) {
      btn.disabled = false;
      btn.textContent = t('old_stop');
    }
    toast(String(err.message || err), 'err');
  }
}
if ($('#trscanstopbtn')) $('#trscanstopbtn').onclick = trStop;

async function trFillCategories() {
  const sel = $('#trcat');
  if (!sel) return;
  const keep = sel.value;
  sel.innerHTML = `<option value="">${esc(t('tr_cat_source'))}</option>`;
  try {
    const res = await api('/api/categories');
    const cats = (res.categories || res || []);
    cats.forEach(c => {
      const o = document.createElement('option');
      o.value = c.category_id != null ? c.category_id : c.id;
      o.textContent = c.category_name || c.name;
      sel.appendChild(o);
    });
    sel.value = keep || '';
  } catch (e) { /* the dropdown keeps only «as in the source» */ }
}

async function trProfilesRefresh(select) {
  const box = $('#trprofilelist');
  if (!box) return;
  try {
    const res = await api('/api/transfer/profiles');
    const list = res.profiles || [];
    const keep = select !== undefined ? select : box.value;
    box.innerHTML = `<option value="">${esc(t('prof_none'))}</option>`
      + list.map(p => `<option value="${esc(p.name)}">${esc(p.name)} — ${p.books} `
        + `${esc(t('books'))}${p.at ? ' · ' + esc(p.at) : ''}</option>`).join('');
    if (keep && list.some(p => p.name === keep)) box.value = keep;
    if ($('#trprofilestate')) {
      $('#trprofilestate').textContent = list.length ? '' : t('prof_empty');
    }
  } catch (err) {
    if ($('#trprofilestate')) $('#trprofilestate').textContent = String(err.message || err);
  }
}

async function trProfileLoad() {
  const name = $('#trprofilelist').value;
  if (!name) { toast(t('prof_pick'), 'err'); return; }
  try {
    const res = await api('/api/transfer/profile?name=' + encodeURIComponent(name));
    if (!res || !res.result) throw new Error(t('prof_bad'));
    if (res.path && $('#trpath')) {
      $('#trpath').value = res.path;
      localStorage.setItem(TR_PATH_KEY, res.path);
    }
    trScanDone({ result: res.result }, res.at);
    toast(t('prof_loaded', { name, when: res.at || '' }));
  } catch (err) {
    toast(String(err.message || err), 'err');
  }
}

async function trProfileSave() {
  const data = state.tr && state.tr.data;
  if (!data) { toast(t('prof_scan_first'), 'err'); return; }
  const guess = (($('#trpath').value || '').trim().split(/[\\/]/).filter(Boolean).pop()) || '';
  const name = (window.prompt(t('prof_name_ph'), guess) || '').trim();
  if (!name) return;
  try {
    const res = await api('/api/transfer/profile', 'POST', {
      action: 'save', name, from: $('#trpath').value.trim(), data });
    toast(t('prof_saved', { name: (res.result && res.result.name) || name }));
    trProfilesRefresh((res.result && res.result.name) || name);
  } catch (err) {
    toast(String(err.message || err), 'err');
  }
}

async function trProfileDelete() {
  const name = $('#trprofilelist').value;
  if (!name) { toast(t('prof_pick'), 'err'); return; }
  if (!window.confirm(t('prof_del_ask', { name }))) return;
  try {
    await api('/api/transfer/profile', 'POST', { action: 'delete', name });
    toast(t('prof_deleted', { name }));
    trProfilesRefresh('');
  } catch (err) {
    toast(String(err.message || err), 'err');
  }
}

async function trShowReport() {
  const path = state.tr && state.tr.reportPath;
  const box = $('#trreport');
  if (!box) return;
  try {
    let name = '';
    if (path) name = String(path).split(/[\\/]/).pop();
    if (!name) {
      const res = await api('/api/olddb/reports');
      const first = (res.reports || []).find(r => String(r.name || '').startsWith('transfer-'))
        || (res.reports || [])[0];
      if (!first) { box.textContent = t('rep_none'); box.style.display = 'block'; return; }
      name = first.name;
    }
    const data = await api('/api/olddb/report?name=' + encodeURIComponent(name));
    box.textContent = data.text || '';
    box.style.display = 'block';
  } catch (err) {
    box.textContent = String(err.message || err);
    box.style.display = 'block';
  }
}

$('#trscanbtn').onclick = () => trScan(false);
if ($('#trrescanbtn')) $('#trrescanbtn').onclick = () => trScan(true);
if ($('#trcatq')) $('#trcatq').oninput = () => trRenderCats();
if ($('#trcatsort')) {
  const box = $('#trcatsort');
  box.value = localStorage.getItem(TR_CAT_SORT_KEY) || 'source';
  box.dataset.ready = '1';
  box.onchange = () => {
    localStorage.setItem(TR_CAT_SORT_KEY, box.value);
    trRenderCats();
  };
}
$('#trpath').onkeydown = ev => { if (ev.key === 'Enter') trScan(false); };
$('#trrunbtn').onclick = trStart;
$('#trstopbtn').onclick = trStop;
$('#trq').oninput = () => trRender();
['ptrforce', 'ptredit', 'ptrstate'].forEach(id => {
  const box = document.getElementById(id);
  if (box) box.onchange = trSelectPolicy;
});
document.querySelectorAll('.oldtabs .btn[data-trtab]').forEach(b => b.onclick = () => {
  state.tr.tab = b.dataset.trtab;
  trRender();
});
$('#trall').onclick = () => {
  trVisible().filter(b => trSelectable(b.kind)).forEach(b => state.tr.sel.add(b.id));
  trRender();
};
$('#trnone').onclick = () => {
  trVisible().forEach(b => state.tr.sel.delete(b.id));
  trRender();
};
$('#trheadcb').onchange = ev => {
  const rows = trVisible();
  if (ev.target.checked) rows.filter(b => trSelectable(b.kind)).forEach(b => state.tr.sel.add(b.id));
  else rows.forEach(b => state.tr.sel.delete(b.id));
  trRender();
};
if ($('#trprofilelist')) {
  $('#trprofileload').onclick = trProfileLoad;
  $('#trprofilesave').onclick = trProfileSave;
  $('#trprofiledel').onclick = trProfileDelete;
  trProfilesRefresh('');
}
if ($('#trreportbtn')) $('#trreportbtn').onclick = trShowReport;

function initImport() {
  if (!$('#impcat')) return;
  if (!$('#impcat').innerHTML.trim()) {
    $('#impcat').innerHTML = (state.categories || []).map(c =>
      `<option value="${c.category_id}">${esc(c.category_name)} (${c.books})</option>`).join('');
  }
  impRender();
}

boot();
