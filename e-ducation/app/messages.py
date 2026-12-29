"""Texts the server itself sends (codes, reminders), in the school's languages."""
M = {
    "en": {"code_signup": "e-Ducation code {code}. Use it to verify your {what}. It expires in {minutes} minutes. Never share it.",
           "code_recover": "e-Ducation password reset code {code}. It expires in {minutes} minutes. If this was not you, ignore it.",
           "pw_changed": "Your e-Ducation password was changed. If this was not you, contact support now.",
           "email": "email", "phone": "phone number", "subject_code": "Your e-Ducation code",
           "reminder": "Reminder: {lesson} ({course}) starts {when}.", "plan": "New plan for {lesson}: {objectives}"},
    "pt": {"code_signup": "Código e-Ducation {code}. Use-o para verificar o seu {what}. Expira em {minutes} minutos. Nunca o partilhe.",
           "code_recover": "Código e-Ducation para redefinir a palavra-passe: {code}. Expira em {minutes} minutos. Se não foi você, ignore.",
           "pw_changed": "A sua palavra-passe e-Ducation foi alterada. Se não foi você, contacte o apoio já.",
           "email": "email", "phone": "número de telefone", "subject_code": "O seu código e-Ducation",
           "reminder": "Lembrete: {lesson} ({course}) começa {when}.", "plan": "Novo plano para {lesson}: {objectives}"},
    "es": {"code_signup": "Código e-Ducation {code}. Úsalo para verificar tu {what}. Caduca en {minutes} minutos. No lo compartas.",
           "code_recover": "Código e-Ducation para restablecer la contraseña: {code}. Caduca en {minutes} minutos. Si no fuiste tú, ignóralo.",
           "pw_changed": "Se cambió tu contraseña de e-Ducation. Si no fuiste tú, contacta con soporte ahora.",
           "email": "correo electrónico", "phone": "número de teléfono", "subject_code": "Tu código de e-Ducation",
           "reminder": "Recordatorio: {lesson} ({course}) empieza {when}.", "plan": "Nuevo plan para {lesson}: {objectives}"},
    "fr": {"code_signup": "Code e-Ducation {code}. Utilisez-le pour vérifier votre {what}. Il expire dans {minutes} minutes. Ne le partagez jamais.",
           "code_recover": "Code e-Ducation pour réinitialiser le mot de passe : {code}. Il expire dans {minutes} minutes. Si ce n'était pas vous, ignorez-le.",
           "pw_changed": "Votre mot de passe e-Ducation a été modifié. Si ce n'était pas vous, contactez le support tout de suite.",
           "email": "e-mail", "phone": "numéro de téléphone", "subject_code": "Votre code e-Ducation",
           "reminder": "Rappel : {lesson} ({course}) commence {when}.", "plan": "Nouveau plan pour {lesson} : {objectives}"},
    "ar": {"code_signup": "رمز e-Ducation: {code}. استخدمه للتحقق من {what}. تنتهي صلاحيته خلال {minutes} دقائق. لا تشاركه مع أحد.",
           "code_recover": "رمز إعادة تعيين كلمة المرور في e-Ducation: {code}. تنتهي صلاحيته خلال {minutes} دقائق. إن لم تكن أنت، تجاهل الرسالة.",
           "pw_changed": "تم تغيير كلمة مرور e-Ducation الخاصة بك. إن لم تكن أنت، تواصل مع الدعم فورًا.",
           "email": "بريدك الإلكتروني", "phone": "رقم هاتفك", "subject_code": "رمز e-Ducation الخاص بك",
           "reminder": "تذكير: {lesson} ({course}) تبدأ {when}.", "plan": "خطة جديدة لـ {lesson}: {objectives}"},
    "zh": {"code_signup": "e-Ducation 验证码 {code}，用于验证您的{what}，{minutes} 分钟内有效。请勿告诉他人。",
           "code_recover": "e-Ducation 重置密码验证码 {code}，{minutes} 分钟内有效。如非本人操作，请忽略。",
           "pw_changed": "您的 e-Ducation 密码已被修改。如非本人操作，请立即联系客服。",
           "email": "邮箱", "phone": "手机号", "subject_code": "您的 e-Ducation 验证码",
           "reminder": "提醒：{lesson}（{course}）将于{when}开始。", "plan": "{lesson} 的新计划：{objectives}"},
    "sw": {"code_signup": "Msimbo wa e-Ducation {code}. Utumie kuthibitisha {what} yako. Unaisha baada ya dakika {minutes}. Usimpe mtu yeyote.",
           "code_recover": "Msimbo wa kubadilisha nenosiri la e-Ducation: {code}. Unaisha baada ya dakika {minutes}. Kama si wewe, puuza.",
           "pw_changed": "Nenosiri lako la e-Ducation limebadilishwa. Kama si wewe, wasiliana na msaada sasa.",
           "email": "barua pepe", "phone": "namba ya simu", "subject_code": "Msimbo wako wa e-Ducation",
           "reminder": "Kumbusho: {lesson} ({course}) inaanza {when}.", "plan": "Mpango mpya wa {lesson}: {objectives}"},
}


def msg(lang, key, **kw):
    table = M.get(lang) or M["en"]
    return (table.get(key) or M["en"][key]).format(**kw)
