# مساحة عمل التقييم القيادي

هذا المشروع يشغّل **ايجنت التقييم القيادي** داخل Claude Code.
- المهارة: `.claude/skills/leadership-assessment-agent/` (المرجع الأساسي: `SKILL.md`)
- ملفات المرشحين: `candidates/<رمز المرشح>/` — لكل مرشح مجلد فيه: السيرة، والمقياس، و`state.md`، وملاحظات المقابلة، و`scores.json`، والتقرير.

## قواعد العمل
- عند رفع سيرة ذاتية أو ذكر مرشح، شغّل مهارة `leadership-assessment-agent` واتبع مراحلها.
- استخدم رمزاً للمرشح (المرشح-أ، المرشح-ب…) في أسماء المجلدات والملفات، لا الاسم الحقيقي.
- **مجلد `candidates/` لا يُرفع إلى GitHub أبداً** (مستثنى في `.gitignore`) لأنه يحتوي بيانات شخصية.
- المخرجات بالعربية الفصحى المهنية.

## تحديث الايجنت
- التعديلات تتم على ملفات `.claude/skills/leadership-assessment-agent/` فقط.
- بعد أي تعديل: شغّل اختبار السكربت ثم احفظ التعديل في git برسالة تصف ما تغيّر:
  `python3 .claude/skills/leadership-assessment-agent/scripts/score_calculator.py .claude/skills/leadership-assessment-agent/assets/scores_template.json`
- سجّل كل تعديل في `CHANGELOG.md`.
