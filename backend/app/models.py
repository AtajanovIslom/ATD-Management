from datetime import datetime, timezone
from app import db


def utc_naive_now():
    """Naive UTC vaqt.

    TIMESTAMP WITHOUT TIME ZONE ustunlariga tz-aware vaqt yozilsa, PostgreSQL uni
    sessiya (lokal) mintaqasiga o'girib, tz'ni olib tashlaydi — natijada o'qishda
    vaqt siljib ketadi. Shuning uchun vaqt hisobida naive UTC ishlatiladi.
    """
    return datetime.now(timezone.utc).replace(tzinfo=None)

team_members = db.Table('team_members',
    db.Column('team_id', db.Integer, db.ForeignKey('teams.id'), primary_key=True),
    db.Column('user_id', db.Integer, db.ForeignKey('users.id'), primary_key=True),
)

project_teams = db.Table('project_teams',
    db.Column('project_id', db.Integer, db.ForeignKey('projects.id'), primary_key=True),
    db.Column('team_id', db.Integer, db.ForeignKey('teams.id'), primary_key=True),
)

task_assignees = db.Table('task_assignees',
    db.Column('task_id', db.Integer, db.ForeignKey('tasks.id'), primary_key=True),
    db.Column('user_id', db.Integer, db.ForeignKey('users.id'), primary_key=True),
)

stage_assignees = db.Table('stage_assignees',
    db.Column('stage_id', db.Integer, db.ForeignKey('project_stages.id'), primary_key=True),
    db.Column('user_id', db.Integer, db.ForeignKey('users.id'), primary_key=True),
)


class Department(db.Model):
    """Boshqarma (ATD direksiyasidagi boshqarmalar)"""
    __tablename__ = 'departments'

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(255), nullable=False, unique=True)
    description = db.Column(db.Text, default='')
    created_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))

    divisions = db.relationship('Division', backref='department', lazy=True, cascade='all, delete-orphan')

    def to_dict(self):
        return {
            'id': self.id,
            'name': self.name,
            'description': self.description or '',
            'created_at': self.created_at.isoformat() if self.created_at else None,
            'division_count': len(self.divisions),
            'divisions': [d.to_dict() for d in self.divisions],
        }

    def to_list_dict(self):
        return {
            'id': self.id,
            'name': self.name,
            'description': self.description or '',
            'division_count': len(self.divisions),
        }


class Division(db.Model):
    """Bo'lim (Boshqarma ichidagi bo'limlar)"""
    __tablename__ = 'divisions'

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(255), nullable=False)
    department_id = db.Column(db.Integer, db.ForeignKey('departments.id'), nullable=False)
    description = db.Column(db.Text, default='')
    is_service_provider = db.Column(db.Boolean, default=False)  # Texnik xizmat bo'limi
    service_api_key = db.Column(db.String(64), nullable=True)   # Tashqi API kaliti
    created_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))

    members = db.relationship('User', backref='division', lazy=True, foreign_keys='User.division_id')

    def to_dict(self):
        return {
            'id': self.id,
            'name': self.name,
            'department_id': self.department_id,
            'department_name': self.department.name if self.department else None,
            'description': self.description or '',
            'is_service_provider': self.is_service_provider or False,
            'service_api_key': self.service_api_key,
            'created_at': self.created_at.isoformat() if self.created_at else None,
            'member_count': len(self.members),
            'members': [{'id': m.id, 'full_name': m.full_name, 'position': m.position or ''} for m in self.members],
        }


class ServiceDepartment(db.Model):
    """Interaktiv xizmatlar bo'limi (kategoriya)"""
    __tablename__ = 'service_departments'

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.Text, nullable=False)
    # True bo'lsa — arizada bu bo'limning bir nechta xizmat turini birga tanlash mumkin
    multi_type = db.Column(db.Boolean, default=False, nullable=False)
    # False bo'lsa — bu toifadagi ariza faqat API orqali keladi, xodim telefon
    # orqali qo'lda yarata olmaydi (masalan Создание учётных записей)
    allow_walkin = db.Column(db.Boolean, default=True, nullable=False)
    created_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))

    types = db.relationship(
        'ServiceType',
        backref='department',
        lazy='select',
        cascade='all, delete-orphan',
        order_by='ServiceType.id',
    )

    def to_dict(self, type_count=None):
        return {
            'id': self.id,
            'name': self.name,
            'multi_type': bool(self.multi_type),
            'allow_walkin': bool(self.allow_walkin),
            'type_count': type_count if type_count is not None else len(self.types),
            'created_at': self.created_at.isoformat() if self.created_at else None,
        }


class ServiceType(db.Model):
    """Interaktiv xizmat turi (bo'lim ichida)"""
    __tablename__ = 'service_types'

    id = db.Column(db.Integer, primary_key=True)
    department_id = db.Column(
        db.Integer,
        db.ForeignKey('service_departments.id', ondelete='CASCADE'),
        nullable=False,
        index=True,
    )
    name = db.Column(db.Text, nullable=False)
    created_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))

    def to_dict(self):
        return {
            'id': self.id,
            'department_id': self.department_id,
            'name': self.name,
            'created_at': self.created_at.isoformat() if self.created_at else None,
        }


# --- M2M: bitta arizada bir nechta xizmat turlari (masalan Создание учётных записей) ---
interactive_request_types = db.Table(
    'interactive_request_types',
    db.Column('request_id', db.Integer,
              db.ForeignKey('interactive_requests.id', ondelete='CASCADE'),
              primary_key=True),
    db.Column('type_id', db.Integer,
              db.ForeignKey('service_types.id'),
              primary_key=True),
)


class InteractiveRequest(db.Model):
    """
    Interaktiv xizmat arizalari.

    Ariza oqimi (statuslari):
      new            — Yangi (arizachi yubordi)
      in_progress    — Ishlash jarayonida (rahbar xodimga biriktirdi, xodim ishlayapti)
      pending_review — Tasdiqlash kutilmoqda (xodim "bajarildi" dedi)
      completed      — Yakunlandi (rahbar tasdiqladi)
      rejected       — Rad etildi

    Qaytarish:
      Rahbar `pending_review` da "Qaytarildi" bosadi — status yana `in_progress`
      ga qaytadi va tarixga log yoziladi. Xodim yana ishlaydi.
    """
    __tablename__ = 'interactive_requests'

    id = db.Column(db.Integer, primary_key=True)
    tracking_id = db.Column(db.String(32), unique=True, nullable=False, index=True)

    # Arizachi ma'lumotlari
    phone_num = db.Column(db.String(30), nullable=False)
    tabel_num = db.Column(db.String(50), nullable=False, index=True)
    department_id = db.Column(db.Integer, db.ForeignKey('service_departments.id'), nullable=False, index=True)
    comment = db.Column(db.Text, default='')

    # ISUP tizimidan tabel_num bo'yicha avtomatik to'ldiriladi
    full_name = db.Column(db.Text, default='')
    position = db.Column(db.Text, default='')
    division = db.Column(db.Text, default='')

    # Ariza qanday yaratilgan: 'public' (API/mobil ilova) yoki 'walkin' (xodim qo'lda kiritdi)
    source = db.Column(db.String(20), default='public')

    # Jarayon
    status = db.Column(db.String(20), default='new', index=True)

    assigned_to = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=True, index=True)
    assigned_by = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=True)
    reviewed_by = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=True)

    result_note = db.Column(db.Text, default='')     # Xodim yozgan bajarish natijasi
    reject_reason = db.Column(db.Text, default='')   # Rahbar rad etish sababi

    return_count = db.Column(db.Integer, default=0)  # Necha marta qaytarilgan

    created_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc), index=True)
    assigned_at = db.Column(db.DateTime)
    submitted_review_at = db.Column(db.DateTime)
    completed_at = db.Column(db.DateTime)

    # Relations
    department = db.relationship('ServiceDepartment', foreign_keys=[department_id], lazy='joined')
    types = db.relationship('ServiceType', secondary=interactive_request_types, lazy='joined')
    assignee = db.relationship('User', foreign_keys=[assigned_to], lazy='joined')
    assigner = db.relationship('User', foreign_keys=[assigned_by], lazy='joined')
    reviewer = db.relationship('User', foreign_keys=[reviewed_by], lazy='joined')
    history = db.relationship(
        'InteractiveRequestHistory',
        backref='request',
        lazy='select',
        cascade='all, delete-orphan',
        order_by='InteractiveRequestHistory.created_at',
    )

    STATUS_LABELS = {
        'new': 'Yangi',
        'in_progress': 'Ishlash jarayonida',
        'pending_review': 'Tasdiqlash kutilmoqda',
        'completed': 'Yakunlandi',
        'rejected': 'Rad etildi',
    }

    def _types_dict(self):
        return [{'id': t.id, 'name': t.name} for t in self.types]

    def to_dict(self):
        return {
            'id': self.id,
            'tracking_id': self.tracking_id,
            'phone_num': self.phone_num,
            'tabel_num': self.tabel_num,
            'full_name': self.full_name or '',
            'position': self.position or '',
            'division': self.division or '',
            'comment': self.comment or '',
            'source': self.source or 'public',
            'department_id': self.department_id,
            'department_name': self.department.name if self.department else None,
            'types': self._types_dict(),
            'status': self.status,
            'status_label': self.STATUS_LABELS.get(self.status, self.status),
            'assigned_to': self.assigned_to,
            'assignee_name': self.assignee.full_name if self.assignee else None,
            'assigned_by': self.assigned_by,
            'assigner_name': self.assigner.full_name if self.assigner else None,
            'reviewed_by': self.reviewed_by,
            'reviewer_name': self.reviewer.full_name if self.reviewer else None,
            'result_note': self.result_note or '',
            'reject_reason': self.reject_reason or '',
            'return_count': self.return_count or 0,
            'created_at': self.created_at.isoformat() if self.created_at else None,
            'assigned_at': self.assigned_at.isoformat() if self.assigned_at else None,
            'submitted_review_at': self.submitted_review_at.isoformat() if self.submitted_review_at else None,
            'completed_at': self.completed_at.isoformat() if self.completed_at else None,
        }

    def to_public(self, with_history=False):
        d = {
            'tracking_id': self.tracking_id,
            'phone_num': self.phone_num,
            'tabel_num': self.tabel_num,
            'full_name': self.full_name or '',
            'position': self.position or '',
            'division': self.division or '',
            'department_name': self.department.name if self.department else None,
            'types': self._types_dict(),
            'comment': self.comment or '',
            'source': self.source or 'public',
            'status': self.status,
            'status_label': self.STATUS_LABELS.get(self.status, self.status),
            'assignee_name': self.assignee.full_name if self.assignee else None,
            'reviewer_name': self.reviewer.full_name if self.reviewer else None,
            'result_note': self.result_note or '',
            'reject_reason': self.reject_reason or '',
            'return_count': self.return_count or 0,
            'created_at': self.created_at.isoformat() if self.created_at else None,
            'completed_at': self.completed_at.isoformat() if self.completed_at else None,
        }
        if with_history:
            d['history'] = [h.to_public() for h in self.history]
        return d


class InteractiveRequestHistory(db.Model):
    """Ariza tarixi — har bir status o'zgarishi log qilinadi"""
    __tablename__ = 'interactive_request_history'

    id = db.Column(db.Integer, primary_key=True)
    request_id = db.Column(db.Integer, db.ForeignKey('interactive_requests.id', ondelete='CASCADE'),
                           nullable=False, index=True)
    status = db.Column(db.String(20), nullable=False)
    actor_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=True)
    actor_name = db.Column(db.String(255), default='')
    note = db.Column(db.Text, default='')
    created_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))

    actor = db.relationship('User', foreign_keys=[actor_id], lazy='joined')

    def to_public(self):
        return {
            'status': self.status,
            'status_label': InteractiveRequest.STATUS_LABELS.get(self.status, self.status),
            'actor_name': self.actor_name or (self.actor.full_name if self.actor else None),
            'note': self.note or '',
            'created_at': self.created_at.isoformat() if self.created_at else None,
        }


class Reminder(db.Model):
    """Foydalanuvchining shaxsiy eslatmalari (kalendar bo'yicha)"""
    __tablename__ = 'reminders'

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id', ondelete='CASCADE'),
                        nullable=False, index=True)
    remind_date = db.Column(db.Date, nullable=False, index=True)
    message = db.Column(db.Text, nullable=False)
    is_completed = db.Column(db.Boolean, default=False, index=True)
    completed_at = db.Column(db.DateTime)
    created_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))
    updated_at = db.Column(db.DateTime,
                           default=lambda: datetime.now(timezone.utc),
                           onupdate=lambda: datetime.now(timezone.utc))

    # Ogohlantirish takrorlanish oralig'i (daqiqada). 0 = takrorlamaslik (faqat login'da bir marta)
    notify_interval = db.Column(db.Integer, default=1440)
    last_notified_at = db.Column(db.DateTime)

    files = db.relationship('ReminderAttachment', backref='reminder', lazy=True, cascade='all, delete-orphan')

    # Maxsus rejim: muddatga LAST_WEEK_DAYS kun qolganda kunlik ogohlantirish
    LAST_WEEK_MODE = -1
    LAST_WEEK_DAYS = 7

    # Interfeys uchun ruxsat etilgan oraliqlar (daqiqa -> nom)
    INTERVAL_LABELS = {
        0: 'Takrorlanmasin',
        LAST_WEEK_MODE: 'Oxirgi haftadan boshlab har kuni',
        60: 'Har soatda',
        120: 'Har 2 soatda',
        360: 'Har 6 soatda',
        720: 'Har 12 soatda',
        1440: 'Har kuni',
        10080: 'Har haftada',
        43200: 'Har oyda',
    }

    def days_left(self):
        from datetime import date as _date
        return (self.remind_date - _date.today()).days if self.remind_date else None

    def is_notification_due(self, now=None):
        """Ogohlantirish ko'rsatish vaqti keldimi?

        `last_notified_at` — TIMESTAMP WITHOUT TIME ZONE ustuni, unga naive UTC
        yoziladi (utc_naive_now()). Shuning uchun taqqoslash ham naive UTC'da.
        """
        interval = self.notify_interval if self.notify_interval is not None else 1440

        if interval == self.LAST_WEEK_MODE:
            # Muddatga bir haftadan ko'p qolgan bo'lsa — jim turamiz
            dl = self.days_left()
            if dl is None or dl > self.LAST_WEEK_DAYS:
                return False
            interval = 1440  # oxirgi haftada — kunlik

        if interval == 0:
            # Takrorlanmaydi — faqat hech qachon ko'rsatilmagan bo'lsa
            return self.last_notified_at is None
        if self.last_notified_at is None:
            return True

        now = now or utc_naive_now()
        last = self.last_notified_at
        if last.tzinfo is not None:
            last = last.astimezone(timezone.utc).replace(tzinfo=None)
        elapsed_minutes = (now - last).total_seconds() / 60
        return elapsed_minutes >= interval

    def to_dict(self):
        rd = self.remind_date
        days_left = self.days_left()
        interval = self.notify_interval if self.notify_interval is not None else 1440
        return {
            'id': self.id,
            'user_id': self.user_id,
            'remind_date': rd.isoformat() if rd else None,
            'message': self.message or '',
            'is_completed': bool(self.is_completed),
            'completed_at': self.completed_at.isoformat() if self.completed_at else None,
            'days_left': days_left,
            'is_overdue': (not self.is_completed) and days_left is not None and days_left < 0,
            'notify_interval': interval,
            'notify_interval_label': self.INTERVAL_LABELS.get(interval, f'Har {interval} daqiqada'),
            'last_notified_at': self.last_notified_at.isoformat() if self.last_notified_at else None,
            'created_at': self.created_at.isoformat() if self.created_at else None,
            'updated_at': self.updated_at.isoformat() if self.updated_at else None,
            'files': [f.to_dict() for f in self.files],
        }


class ReminderAttachment(db.Model):
    __tablename__ = 'reminder_attachments'

    id = db.Column(db.Integer, primary_key=True)
    reminder_id = db.Column(db.Integer, db.ForeignKey('reminders.id', ondelete='CASCADE'), nullable=False)
    filename = db.Column(db.String(255), nullable=False)
    original_name = db.Column(db.String(255), nullable=False)
    file_size = db.Column(db.Integer)
    uploaded_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))

    def to_dict(self):
        return {
            'id': self.id,
            'reminder_id': self.reminder_id,
            'filename': self.filename,
            'original_name': self.original_name,
            'file_size': self.file_size,
            'download_url': f'/reminders/files/{self.filename}',
        }


class Vacation(db.Model):
    """Xodim tatili (yillik, haqsiz, kasallik).

    Rahbar (admin/department_admin/superadmin) hodimga tatil beradi.
    Tatildagi xodimga vazifa/interaktiv ariza yuklab bo'lmaydi.
    Xodim o'ziga o'zi tatil bera olmaydi.
    """
    __tablename__ = 'vacations'

    TYPE_LABELS = {
        'annual': 'Yillik tatil (otpuska)',
        'unpaid': 'Haq to\'lanmaydigan (BS)',
        'sick': 'Kasallik (balnishniy)',
        'otgul': "O'tgul (ishlab berilgan vaqt uchun)",
    }

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id', ondelete='CASCADE'),
                        nullable=False, index=True)
    type = db.Column(db.String(20), nullable=False)  # annual|unpaid|sick
    from_date = db.Column(db.Date, nullable=False, index=True)
    to_date = db.Column(db.Date, nullable=False, index=True)
    note = db.Column(db.Text, default='')
    granted_by = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    created_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))

    user = db.relationship('User', foreign_keys=[user_id], lazy='joined')
    granter = db.relationship('User', foreign_keys=[granted_by], lazy='joined')

    def is_active_on(self, d=None):
        from datetime import date as _date
        d = d or _date.today()
        return self.from_date <= d <= self.to_date

    def to_dict(self):
        return {
            'id': self.id,
            'user_id': self.user_id,
            'user_name': self.user.full_name if self.user else None,
            'type': self.type,
            'type_label': self.TYPE_LABELS.get(self.type, self.type),
            'from_date': self.from_date.isoformat() if self.from_date else None,
            'to_date': self.to_date.isoformat() if self.to_date else None,
            'note': self.note or '',
            'granted_by': self.granted_by,
            'granter_name': self.granter.full_name if self.granter else None,
            'is_active': self.is_active_on(),
            'created_at': self.created_at.isoformat() if self.created_at else None,
        }


class WorkLog(db.Model):
    """Eski kunlik qo'shimcha hisobot (arxiv).

    Kunlik hisobot yuritish tizimdan olib tashlangan — ish faqat vazifa orqali
    yuritiladi. Avval yozilganlar shu jadvalda saqlanib qoladi va har biridan
    vazifa yasalgan (services/work_log_migration.py, `migrated_task_id`).
    Yangi yozuv yaratilmaydi.
    """
    __tablename__ = 'work_logs'

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id', ondelete='CASCADE'),
                        nullable=False, index=True)
    work_date = db.Column(db.Date, nullable=False, index=True)
    content = db.Column(db.Text, nullable=False)
    project_id = db.Column(db.Integer, db.ForeignKey('projects.id', ondelete='SET NULL'), nullable=True)
    task_id = db.Column(db.Integer, db.ForeignKey('tasks.id', ondelete='SET NULL'), nullable=True)
    interactive_request_id = db.Column(db.Integer, db.ForeignKey('interactive_requests.id', ondelete='SET NULL'), nullable=True)
    # Status: pending (kutilmoqda), approved (tasdiqlangan), returned (qaytarilgan)
    status = db.Column(db.String(20), default='pending', index=True)
    approved_by = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=True)
    approved_at = db.Column(db.DateTime)
    return_reason = db.Column(db.Text, default='')
    # Kunlik hisobot yuritish olib tashlandi: har bir yozuvdan vazifa (Task)
    # yasalgan va uning ID'si shu yerda. Tashqi kalit emas — vazifa keyin
    # o'chirilsa ham hisobot "o'tkazilgan" bo'lib qoladi (qayta yaratilmaydi).
    migrated_task_id = db.Column(db.Integer, nullable=True)
    created_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))
    updated_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc),
                           onupdate=lambda: datetime.now(timezone.utc))

    user = db.relationship('User', foreign_keys=[user_id], lazy='joined')
    approver = db.relationship('User', foreign_keys=[approved_by], lazy='joined')
    project = db.relationship('Project', foreign_keys=[project_id], lazy='joined')
    task = db.relationship('Task', foreign_keys=[task_id], lazy='joined')
    interactive_request = db.relationship('InteractiveRequest', foreign_keys=[interactive_request_id], lazy='joined')

    def ref_label(self):
        if self.project:
            return f"Loyiha: {self.project.name}"
        if self.task:
            return f"Vazifa: {self.task.name}"
        if self.interactive_request:
            types = ", ".join(t.name for t in self.interactive_request.types) or self.interactive_request.tracking_id
            return f"Interaktiv: {types}"
        return "—"

    def to_dict(self):
        return {
            'id': self.id,
            'user_id': self.user_id,
            'user_name': self.user.full_name if self.user else None,
            'user_position': self.user.position if self.user else None,
            'work_date': self.work_date.isoformat() if self.work_date else None,
            'content': self.content or '',
            'project_id': self.project_id,
            'project_name': self.project.name if self.project else None,
            'task_id': self.task_id,
            'task_name': self.task.name if self.task else None,
            'interactive_request_id': self.interactive_request_id,
            'interactive_label': (
                ", ".join(t.name for t in self.interactive_request.types) or self.interactive_request.tracking_id
            ) if self.interactive_request else None,
            'ref_label': self.ref_label(),
            'status': self.status or 'pending',
            'approved_by': self.approved_by,
            'approver_name': self.approver.full_name if self.approver else None,
            'approved_at': self.approved_at.isoformat() if self.approved_at else None,
            'return_reason': self.return_reason or '',
            'created_at': self.created_at.isoformat() if self.created_at else None,
            'updated_at': self.updated_at.isoformat() if self.updated_at else None,
        }


class AuditLog(db.Model):
    """Loyiha bo'ylab barcha muhim amallar tarixi (kim, qachon, nima qildi)"""
    __tablename__ = 'audit_logs'

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=True, index=True)
    user_name = db.Column(db.String(255), default='')
    user_role = db.Column(db.String(30), default='')

    action = db.Column(db.String(50), nullable=False, index=True)
    # create | update | delete | assign | approve | return | reject | login | ...

    entity_type = db.Column(db.String(80), nullable=False, index=True)
    # user | department | division | team | project | task | service_department |
    # service_type | interactive_request | role | ...

    entity_id = db.Column(db.Integer, nullable=True)
    entity_label = db.Column(db.Text, default='')  # inson uchun tushunarli nom
    details = db.Column(db.Text, default='')       # qo'shimcha izoh yoki JSON
    ip_address = db.Column(db.String(50), default='')

    created_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc), index=True)

    user = db.relationship('User', foreign_keys=[user_id], lazy='joined')

    def to_dict(self):
        return {
            'id': self.id,
            'user_id': self.user_id,
            'user_name': self.user_name or (self.user.full_name if self.user else ''),
            'user_role': self.user_role or '',
            'action': self.action,
            'entity_type': self.entity_type,
            'entity_id': self.entity_id,
            'entity_label': self.entity_label or '',
            'details': self.details or '',
            'ip_address': self.ip_address or '',
            'created_at': self.created_at.isoformat() if self.created_at else None,
        }


class ServiceRequest(db.Model):
    """Kombinat miqyosida API orqali kelib tushgan texnik xizmat so'rovlari"""
    __tablename__ = 'service_requests'

    id = db.Column(db.Integer, primary_key=True)
    external_id = db.Column(db.String(64), unique=True, nullable=False)  # Mobil ilovadagi zayavka ID
    division_id = db.Column(db.Integer, db.ForeignKey('divisions.id'), nullable=False)

    # Arizachi ma'lumotlari
    submitter_name = db.Column(db.String(255), nullable=False)
    submitter_phone = db.Column(db.String(50), default='')
    submitter_email = db.Column(db.String(255), default='')
    submitter_address = db.Column(db.String(500), default='')

    # So'rov mazmuni
    category = db.Column(db.String(100), default='')  # Turi (masalan: "internet", "video kuzatuv")
    title = db.Column(db.String(500), nullable=False)
    description = db.Column(db.Text, default='')
    priority = db.Column(db.String(20), default='normal')  # low, normal, high, urgent

    # Holat
    status = db.Column(db.String(30), default='new')
    # new, accepted, in_progress, completed, rejected

    # Jarayon
    assigned_to = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=True)
    accepted_at = db.Column(db.DateTime)
    started_at = db.Column(db.DateTime)
    completed_at = db.Column(db.DateTime)
    result_note = db.Column(db.Text, default='')
    reject_reason = db.Column(db.Text, default='')

    created_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))
    updated_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc),
                           onupdate=lambda: datetime.now(timezone.utc))

    assignee = db.relationship('User', foreign_keys=[assigned_to], lazy=True)
    division = db.relationship('Division', foreign_keys=[division_id], lazy=True)

    STATUS_LABELS = {
        'new': "Yangi (qabul qilinmagan)",
        'accepted': "Qabul qilingan",
        'in_progress': "Jarayonda",
        'completed': "Ijobiy bajarilgan",
        'rejected': "Rad etilgan",
    }

    def to_dict(self):
        return {
            'id': self.id,
            'external_id': self.external_id,
            'division_id': self.division_id,
            'division_name': self.division.name if self.division else None,
            'submitter_name': self.submitter_name,
            'submitter_phone': self.submitter_phone or '',
            'submitter_email': self.submitter_email or '',
            'submitter_address': self.submitter_address or '',
            'category': self.category or '',
            'title': self.title,
            'description': self.description or '',
            'priority': self.priority,
            'status': self.status,
            'status_label': self.STATUS_LABELS.get(self.status, self.status),
            'assigned_to': self.assigned_to,
            'assignee_name': self.assignee.full_name if self.assignee else None,
            'accepted_at': self.accepted_at.isoformat() if self.accepted_at else None,
            'started_at': self.started_at.isoformat() if self.started_at else None,
            'completed_at': self.completed_at.isoformat() if self.completed_at else None,
            'result_note': self.result_note or '',
            'reject_reason': self.reject_reason or '',
            'created_at': self.created_at.isoformat() if self.created_at else None,
            'updated_at': self.updated_at.isoformat() if self.updated_at else None,
        }

    def to_public_status(self):
        """Mobil ilovaga qaytariladigan qisqa holat"""
        return {
            'external_id': self.external_id,
            'status': self.status,
            'status_label': self.STATUS_LABELS.get(self.status, self.status),
            'assignee_name': self.assignee.full_name if self.assignee else None,
            'accepted_at': self.accepted_at.isoformat() if self.accepted_at else None,
            'started_at': self.started_at.isoformat() if self.started_at else None,
            'completed_at': self.completed_at.isoformat() if self.completed_at else None,
            'result_note': self.result_note or '',
            'reject_reason': self.reject_reason or '',
            'created_at': self.created_at.isoformat() if self.created_at else None,
            'updated_at': self.updated_at.isoformat() if self.updated_at else None,
        }


class AdminPermission(db.Model):
    """Admin foydalanuvchiga berilgan huquqlar"""
    __tablename__ = 'admin_permissions'

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), unique=True, nullable=False)
    permissions = db.Column(db.JSON, default=list)
    updated_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))

    user = db.relationship('User', backref=db.backref('admin_permission', uselist=False))

    def to_dict(self):
        return {
            'id': self.id,
            'user_id': self.user_id,
            'permissions': self.permissions or [],
            'updated_at': self.updated_at.isoformat() if self.updated_at else None,
        }


class RolePage(db.Model):
    """Rol ↔ sahifa ko'rinishi matritsasi.

    Bir rol uchun yozuv bo'lsa — o'sha rolning ko'rinishi to'liq shu yozuvlar
    bilan aniqlanadi (utils.DEFAULT_ROLE_PAGES o'rniga). Yozuv bo'lmasa
    standart qiymat ishlaydi, shuning uchun bo'sh jadval = avvalgi xatti-harakat.
    """
    __tablename__ = 'role_pages'

    id = db.Column(db.Integer, primary_key=True)
    role = db.Column(db.String(30), nullable=False, index=True)
    page = db.Column(db.String(50), nullable=False)
    allowed = db.Column(db.Boolean, default=True, nullable=False)
    updated_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc),
                           onupdate=lambda: datetime.now(timezone.utc))

    __table_args__ = (
        db.UniqueConstraint('role', 'page', name='uq_role_pages_role_page'),
    )

    def to_dict(self):
        return {
            'role': self.role,
            'page': self.page,
            'allowed': bool(self.allowed),
            'updated_at': self.updated_at.isoformat() if self.updated_at else None,
        }


class UserPage(db.Model):
    """Alohida xodimga berilgan sahifa ruxsati (rol qiymati ustidan).

    Xodim uchun yozuv bo'lsa — uning ko'rinishi to'liq shu yozuvlar bilan
    aniqlanadi va roli o'zgargani ta'sir qilmaydi. Yozuv bo'lmasa roldagi
    umumiy qiymat ishlaydi. Bir bo'limda 8 ta rahbar bo'lib, ularning
    ba'zilariga qo'shimcha oyna kerak bo'lgani uchun qo'shildi.
    """
    __tablename__ = 'user_pages'

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id', ondelete='CASCADE'),
                        nullable=False, index=True)
    page = db.Column(db.String(50), nullable=False)
    allowed = db.Column(db.Boolean, default=True, nullable=False)
    updated_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc),
                           onupdate=lambda: datetime.now(timezone.utc))

    __table_args__ = (
        db.UniqueConstraint('user_id', 'page', name='uq_user_pages_user_page'),
    )

    def to_dict(self):
        return {
            'user_id': self.user_id,
            'page': self.page,
            'allowed': bool(self.allowed),
            'updated_at': self.updated_at.isoformat() if self.updated_at else None,
        }


class RolePermission(db.Model):
    """Rol ↔ qo'shimcha huquq matritsasi (masalan "Loyihani o'chirish").

    Ilgari qo'shimcha huquqlar faqat bitta xodimga berilardi
    (`admin_permissions`). Bir roldagi hamma xodimga bir xil huquq kerak
    bo'lgan holat ko'p uchragani uchun rol darajasi qo'shildi. Yozuv
    bo'lmasa — o'sha rolga qo'shimcha huquq berilmagan, ya'ni bo'sh jadval
    avvalgi xatti-harakatning aynan o'zi.
    """
    __tablename__ = 'role_permissions'

    id = db.Column(db.Integer, primary_key=True)
    role = db.Column(db.String(30), nullable=False, index=True)
    permission = db.Column(db.String(50), nullable=False)
    allowed = db.Column(db.Boolean, default=True, nullable=False)
    updated_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc),
                           onupdate=lambda: datetime.now(timezone.utc))

    __table_args__ = (
        db.UniqueConstraint('role', 'permission', name='uq_role_permissions_role_perm'),
    )

    def to_dict(self):
        return {
            'role': self.role,
            'permission': self.permission,
            'allowed': bool(self.allowed),
            'updated_at': self.updated_at.isoformat() if self.updated_at else None,
        }


class User(db.Model):
    __tablename__ = 'users'

    id = db.Column(db.Integer, primary_key=True)
    full_name = db.Column(db.String(255), nullable=False)
    department = db.Column(db.String(255), nullable=False)
    position = db.Column(db.String(255), default='')
    tab_number = db.Column(db.String(50), unique=True, nullable=False)
    login = db.Column(db.String(100), unique=True, nullable=True)
    password_hash = db.Column(db.String(255), nullable=True)
    plain_password = db.Column(db.String(255), default='')
    # superadmin | admin (Boshqarma rahbari) | department_admin (Bo'lim rahbari) | user
    role = db.Column(db.String(20), default='user')
    email = db.Column(db.String(255), nullable=True)
    phone = db.Column(db.String(50), nullable=True)
    is_active = db.Column(db.Boolean, default=True)
    registration_token = db.Column(db.String(64), unique=True, nullable=True)
    division_id = db.Column(db.Integer, db.ForeignKey('divisions.id'), nullable=True)
    department_id = db.Column(db.Integer, db.ForeignKey('departments.id'), nullable=True)
    # Xodim ishlaydigan interaktiv ariza toifalari (service_departments.id
    # ro'yxati) — faqat rol berishda beriladi. NULL / bo'sh — hech biri.
    interactive_categories = db.Column(db.JSON, nullable=True)
    created_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))

    managed_department = db.relationship('Department', foreign_keys=[department_id], lazy=True)

    def to_dict(self, with_secrets=False, with_password=False):
        """Xodim ma'lumotlari.

        Parol va ro'yxatdan o'tish tokeni standart holatda QAYTARILMAYDI —
        ilgari ular har javobda bor edi va `/users/workers` orqali oddiy
        xodim ham barchaning parolini ko'ra olardi.
          with_secrets  — ro'yxatdan o'tish havolasi va boshqarish belgisi;
                          xodimni boshqara oladigan rahbarga (routes/users.py)
          with_password — ochiq parol; FAQAT Bosh Administratorga. Boshqa
                          rahbarlar (boshqarma/bo'lim) parolni ko'rmaydi va
                          o'zgartira olmaydi.
        """
        div = self.division
        dept = self.managed_department
        categories = self.effective_interactive_categories()
        data = {
            'id': self.id,
            'full_name': self.full_name,
            'department': self.department,
            'position': self.position or '',
            'tab_number': self.tab_number,
            'login': self.login,
            'role': self.role,
            'email': self.email or '',
            'phone': self.phone or '',
            'is_active': self.is_active,
            'has_registration': bool(self.registration_token),
            'division_id': self.division_id,
            'division_name': div.name if div else None,
            # Interaktiv arizalar bilan ishlaydimi. Nomi eski mijozlar (mobil
            # ilova) uchun saqlandi — endi bo'lim belgisidan emas, rol berishda
            # berilgan toifalardan hisoblanadi.
            'division_is_service_provider': bool(categories),
            'interactive_categories': categories,
            'department_id': self.department_id,
            'department_name': dept.name if dept else None,
            # Amaldagi qo'shimcha huquqlar (masalan 'project.edit') — rolga
            # berilgani va xodimning shaxsiysi birgalikda. Frontend `can()`
            # shu ro'yxatga qaraydi.
            'permissions': self.effective_permissions(),
            'active_vacation': self._active_vacation_dict(),
            'created_at': self.created_at.isoformat() if self.created_at else None,
        }
        if with_secrets:
            data['registration_token'] = self.registration_token
            # Frontend boshqarish tugmalarini shu belgiga qarab ko'rsatadi
            data['can_manage'] = True
        if with_password:
            data['plain_password'] = self.plain_password or ''
        return data

    def to_brief(self):
        """Ro'yxatlar uchun yengil ko'rinish (tanlash oynalari, guruh a'zolari)."""
        div = self.division
        dept = self.managed_department
        return {
            'id': self.id,
            'full_name': self.full_name,
            'position': self.position or '',
            'department': self.department or '',
            'role': self.role,
            'division_id': self.division_id,
            'division_name': div.name if div else None,
            'department_id': self.department_id,
            'department_name': dept.name if dept else None,
            'is_active': self.is_active,
        }

    def extra_permissions(self):
        """Aynan shu xodimga alohida berilgan huquqlar (roldan tashqari)."""
        ap = self.admin_permission
        return list(ap.permissions or []) if ap else []

    def effective_permissions(self):
        """Amaldagi huquqlar: roliga berilgani + shaxsiy berilgani."""
        from app.utils import effective_permissions
        return effective_permissions(self)

    def effective_interactive_categories(self):
        """Amaldagi interaktiv ariza toifalari (utils.interactive_categories_for)"""
        from app.utils import interactive_categories_for
        return interactive_categories_for(self)

    def _active_vacation_dict(self):
        """Bugun amalda bo'lgan tatil (agar bor bo'lsa) — assignee ro'yxatida
        yon belgi sifatida ko'rsatish uchun."""
        from datetime import date as _date
        today = _date.today()
        v = Vacation.query.filter(
            Vacation.user_id == self.id,
            Vacation.from_date <= today,
            Vacation.to_date >= today,
        ).order_by(Vacation.from_date.desc()).first()
        if not v:
            return None
        return {
            'type': v.type,
            'type_label': Vacation.TYPE_LABELS.get(v.type, v.type),
            'from_date': v.from_date.isoformat(),
            'to_date': v.to_date.isoformat(),
        }


class Team(db.Model):
    __tablename__ = 'teams'

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(255), nullable=False)
    created_by = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=True)
    department_id = db.Column(db.Integer, db.ForeignKey('departments.id'), nullable=True)
    # Bo'lim rahbari tuzgan guruh o'z bo'limiga bog'lanadi — shu ustun orqali u
    # guruhini keyinchalik tahrirlay va o'chira oladi (boshqa bo'limnikiga
    # tegmasdan). Eski yozuvlarda NULL bo'ladi, o'shanda `created_by` ishlaydi.
    division_id = db.Column(db.Integer, db.ForeignKey('divisions.id'), nullable=True)
    created_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))

    creator = db.relationship('User', foreign_keys=[created_by], lazy=True)
    department = db.relationship('Department', foreign_keys=[department_id], lazy=True)
    division = db.relationship('Division', foreign_keys=[division_id], lazy=True)
    members = db.relationship('User', secondary=team_members, backref='teams', lazy=True)

    def to_dict(self):
        return {
            'id': self.id,
            'name': self.name,
            'created_by': self.created_by,
            'creator_name': self.creator.full_name if self.creator else None,
            'department_id': self.department_id,
            'department_name': self.department.name if self.department else None,
            'division_id': self.division_id,
            'division_name': self.division.name if self.division else None,
            'created_at': self.created_at.isoformat() if self.created_at else None,
            'members': [{'id': m.id, 'full_name': m.full_name, 'position': m.position or '', 'department': m.department, 'department_id': m.department_id, 'division_id': m.division_id} for m in self.members],
        }


class Project(db.Model):
    """Loyiha.

    Holatlar (status):
      active     — Faol (ish ketyapti)
      completed  — Tugallangan (barcha bosqichlar bajarilgach rahbar yakunlagan)
      cancelled  — Bekor qilingan
      inactive   — Nofaol (vaqtincha to'xtatilgan)

    Eski `on_hold` qiymati `inactive` ga ko'chiriladi (app/__init__.py migratsiyasi).
    """
    __tablename__ = 'projects'

    STATUS_ACTIVE = 'active'
    STATUS_COMPLETED = 'completed'
    STATUS_CANCELLED = 'cancelled'
    STATUS_INACTIVE = 'inactive'
    STATUSES = (STATUS_ACTIVE, STATUS_COMPLETED, STATUS_CANCELLED, STATUS_INACTIVE)

    STATUS_LABELS = {
        STATUS_ACTIVE: 'Faol',
        STATUS_COMPLETED: 'Tugallangan',
        STATUS_CANCELLED: 'Bekor qilingan',
        STATUS_INACTIVE: 'Nofaol',
    }

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(255), nullable=False)
    description = db.Column(db.Text, default='')
    status = db.Column(db.String(50), default='active')
    start_date = db.Column(db.DateTime)
    deadline = db.Column(db.DateTime)
    created_by = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    created_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))
    completed_at = db.Column(db.DateTime)
    cancelled_at = db.Column(db.DateTime)
    cancel_reason = db.Column(db.Text, default='')

    creator = db.relationship('User', backref='created_projects', lazy=True)
    teams = db.relationship('Team', secondary=project_teams, backref='projects', lazy=True)
    stages = db.relationship('ProjectStage', backref='project', lazy=True, cascade='all, delete-orphan', order_by='ProjectStage.order')
    attachments = db.relationship('ProjectAttachment', backref='project', lazy=True, cascade='all, delete-orphan')
    reports = db.relationship('DailyReport', backref='project', lazy=True, cascade='all, delete-orphan', order_by='DailyReport.created_at.desc()')

    def current_stage(self):
        for s in sorted(self.stages, key=lambda x: x.order):
            if s.status != 'completed':
                return s
        return self.stages[-1] if self.stages else None

    def progress_percent(self):
        if not self.stages:
            return 0
        done = sum(1 for s in self.stages if s.status == 'completed')
        return round(done / len(self.stages) * 100)

    def all_stages_done(self):
        """Barcha bosqichlar tasdiqlanganmi — loyihani yakunlash sharti."""
        return bool(self.stages) and all(s.status == 'completed' for s in self.stages)

    def can_finish(self):
        """Yakunlash tugmasi ko'rinsinmi: hali yakunlanmagan va bosqichlar tayyor."""
        return self.status not in (self.STATUS_COMPLETED, self.STATUS_CANCELLED) \
            and self.all_stages_done()

    @property
    def is_overdue(self):
        """Kechikkan — faol loyiha muddati o'tgan. Barcha bosqichlari tayyor,
        faqat rahbar yakunlashini kutayotgan loyiha oxirgi bosqich tugagan
        vaqtga qarab baholanadi (vazifadagi submitted_at kabi)."""
        if (self.status or 'active') != self.STATUS_ACTIVE or not self.deadline:
            return False
        at = datetime.utcnow()
        if self.all_stages_done():
            done = [Task._naive(s.completed_at) for s in self.stages if s.completed_at]
            at = max(done) if done else at
        return at > Task._naive(self.deadline)

    @property
    def in_review(self):
        """Rahbar qarorini kutyapti: tekshiruvdagi bosqichi bor yoki barcha
        bosqichlari tayyor, lekin loyiha hali yakunlanmagan."""
        if (self.status or 'active') != self.STATUS_ACTIVE:
            return False
        return self.can_finish() or any(s.status == 'review' for s in self.stages)

    def bucket(self):
        """Ro'yxat oynasi: active | overdue | completed | cancelled | inactive.
        Har loyiha faqat bittasiga tushadi, shuning uchun sonlar jami bilan
        mos keladi. "Tekshiruvda" oynasi ulardan mustaqil (in_review)."""
        status = self.status or 'active'
        if status == 'on_hold':
            return self.STATUS_INACTIVE
        if status == self.STATUS_ACTIVE and self.is_overdue:
            return 'overdue'
        return status

    def department(self):
        """Loyiha tegishli bo'lgan boshqarma — yaratuvchisi bo'yicha."""
        return self.creator.managed_department if self.creator else None

    def _status_fields(self):
        dept = self.department()
        return {
            'status': self.status,
            'status_label': self.STATUS_LABELS.get(self.status, self.status),
            'completed_at': self.completed_at.isoformat() if self.completed_at else None,
            'cancelled_at': self.cancelled_at.isoformat() if self.cancelled_at else None,
            'cancel_reason': self.cancel_reason or '',
            'department_id': self.creator.department_id if self.creator else None,
            'department_name': dept.name if dept else None,
        }

    def to_dict(self):
        cur = self.current_stage()
        return {
            'id': self.id,
            'name': self.name,
            'description': self.description,
            'start_date': self.start_date.isoformat() if self.start_date else None,
            'deadline': self.deadline.isoformat() if self.deadline else None,
            'created_by': self.created_by,
            'creator_name': self.creator.full_name if self.creator else None,
            'created_at': self.created_at.isoformat() if self.created_at else None,
            'teams': [t.to_dict() for t in self.teams],
            'stages': [s.to_dict() for s in sorted(self.stages, key=lambda x: x.order)],
            'attachments': [a.to_dict() for a in self.attachments],
            'current_stage': cur.to_dict() if cur else None,
            'progress': self.progress_percent(),
            'all_stages_done': self.all_stages_done(),
            'can_finish': self.can_finish(),
            **self._status_fields(),
        }

    def to_list_dict(self):
        cur = self.current_stage()
        return {
            'id': self.id,
            'name': self.name,
            'start_date': self.start_date.isoformat() if self.start_date else None,
            'deadline': self.deadline.isoformat() if self.deadline else None,
            'created_at': self.created_at.isoformat() if self.created_at else None,
            'created_by': self.created_by,
            'creator_name': self.creator.full_name if self.creator else None,
            'teams': [{'id': t.id, 'name': t.name, 'member_count': len(t.members)} for t in self.teams],
            'stage_count': len(self.stages),
            'current_stage_name': cur.name if cur else None,
            'is_overdue': self.is_overdue,
            'in_review': self.in_review,
            'progress': self.progress_percent(),
            'can_finish': self.can_finish(),
            **self._status_fields(),
        }


class ProjectStage(db.Model):
    __tablename__ = 'project_stages'

    id = db.Column(db.Integer, primary_key=True)
    project_id = db.Column(db.Integer, db.ForeignKey('projects.id'), nullable=False)
    name = db.Column(db.String(255), nullable=False)
    order = db.Column(db.Integer, nullable=False)
    status = db.Column(db.String(50), default='pending')
    start_date = db.Column(db.DateTime)  # rejalashtirilgan boshlash sanasi
    deadline = db.Column(db.DateTime)
    team_id = db.Column(db.Integer, db.ForeignKey('teams.id'))
    assignee_id = db.Column(db.Integer, db.ForeignKey('users.id'))
    started_at = db.Column(db.DateTime)  # amalda boshlangan vaqt
    completed_at = db.Column(db.DateTime)

    team = db.relationship('Team', lazy=True)
    assignee = db.relationship('User', lazy=True)
    assignees = db.relationship('User', secondary=stage_assignees, lazy=True)
    sub_stages = db.relationship('SubStage', backref='stage', lazy=True, cascade='all, delete-orphan', order_by='SubStage.order')

    @property
    def is_overdue(self):
        now = datetime.utcnow()
        dl = self.deadline.replace(tzinfo=None) if self.deadline and self.deadline.tzinfo else self.deadline
        if dl and self.status == 'completed' and self.completed_at:
            ca = self.completed_at.replace(tzinfo=None) if self.completed_at.tzinfo else self.completed_at
            return ca > dl
        if dl and self.status != 'completed':
            return now > dl
        return False

    def to_dict(self):
        return {
            'id': self.id,
            'project_id': self.project_id,
            'name': self.name,
            'order': self.order,
            'status': self.status,
            'start_date': self.start_date.isoformat() if self.start_date else None,
            'deadline': self.deadline.isoformat() if self.deadline else None,
            'team_id': self.team_id,
            'team_name': self.team.name if self.team else None,
            'team_members': [{'id': m.id, 'full_name': m.full_name, 'position': m.position or ''} for m in self.team.members] if self.team else [],
            'assignee_id': self.assignee_id,
            'assignee_name': self.assignee.full_name if self.assignee else None,
            'assignees': [{'id': a.id, 'full_name': a.full_name, 'position': a.position or ''} for a in self.assignees],
            'started_at': self.started_at.isoformat() if self.started_at else None,
            'completed_at': self.completed_at.isoformat() if self.completed_at else None,
            'is_overdue': self.is_overdue,
            'sub_stages': [ss.to_dict() for ss in sorted(self.sub_stages, key=lambda x: x.order)],
        }


class SubStage(db.Model):
    __tablename__ = 'sub_stages'

    id = db.Column(db.Integer, primary_key=True)
    stage_id = db.Column(db.Integer, db.ForeignKey('project_stages.id'), nullable=False)
    name = db.Column(db.String(255), nullable=False)
    order = db.Column(db.Integer, nullable=False)
    status = db.Column(db.String(50), default='pending')
    created_by = db.Column(db.Integer, db.ForeignKey('users.id'))
    completed_at = db.Column(db.DateTime)
    # Tamomlashda xodim yozgan "nimalar qilindi" izohi va kim tamomlagani
    result_note = db.Column(db.Text, default='')
    completed_by = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=True)
    created_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))

    creator = db.relationship('User', foreign_keys=[created_by], lazy=True)
    completer = db.relationship('User', foreign_keys=[completed_by], lazy=True)

    def to_dict(self):
        return {
            'id': self.id,
            'stage_id': self.stage_id,
            'name': self.name,
            'order': self.order,
            'status': self.status,
            'created_by': self.created_by,
            'creator_name': self.creator.full_name if self.creator else None,
            'completed_at': self.completed_at.isoformat() if self.completed_at else None,
            'result_note': self.result_note or '',
            'completed_by': self.completed_by,
            'completer_name': self.completer.full_name if self.completer else None,
            'created_at': self.created_at.isoformat() if self.created_at else None,
        }


class ProjectAttachment(db.Model):
    __tablename__ = 'project_attachments'

    id = db.Column(db.Integer, primary_key=True)
    project_id = db.Column(db.Integer, db.ForeignKey('projects.id'), nullable=False)
    filename = db.Column(db.String(255), nullable=False)
    original_name = db.Column(db.String(255), nullable=False)
    file_size = db.Column(db.Integer)
    uploaded_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))

    def to_dict(self):
        return {
            'id': self.id,
            'project_id': self.project_id,
            'filename': self.filename,
            'original_name': self.original_name,
            'file_size': self.file_size,
            'download_url': f'/projects/files/{self.filename}',
        }


class DailyReport(db.Model):
    __tablename__ = 'daily_reports'

    id = db.Column(db.Integer, primary_key=True)
    project_id = db.Column(db.Integer, db.ForeignKey('projects.id'), nullable=False)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    content = db.Column(db.Text, nullable=False)
    stage_id = db.Column(db.Integer, db.ForeignKey('project_stages.id'))
    created_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))

    user = db.relationship('User', backref='reports', lazy=True)
    stage = db.relationship('ProjectStage', backref='reports', lazy=True)
    files = db.relationship('ReportAttachment', backref='report', lazy=True, cascade='all, delete-orphan')

    def to_dict(self):
        return {
            'id': self.id,
            'project_id': self.project_id,
            'user_id': self.user_id,
            'user_name': self.user.full_name if self.user else None,
            'user_position': self.user.position if self.user else None,
            'content': self.content,
            'stage_id': self.stage_id,
            'stage_name': self.stage.name if self.stage else None,
            'created_at': self.created_at.isoformat() if self.created_at else None,
            'files': [f.to_dict() for f in self.files],
        }


class Task(db.Model):
    """Vazifa.

    Holatlar (status):
      active / in_progress / review / returned — ishdagi (faol) holatlar
      completed  — Tugallangan (rahbar tasdiqladi)
      cancelled  — Bekor qilingan (rahbar bekor qildi)
    """
    __tablename__ = 'tasks'

    STATUS_COMPLETED = 'completed'
    STATUS_CANCELLED = 'cancelled'
    # "Faol" oynasiga tushadigan holatlar
    ACTIVE_STATUSES = ('active', 'in_progress', 'review', 'returned')

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(255), nullable=False)
    description = db.Column(db.Text, default='')
    status = db.Column(db.String(50), default='active')
    start_date = db.Column(db.DateTime)
    deadline = db.Column(db.DateTime)
    team_id = db.Column(db.Integer, db.ForeignKey('teams.id'))
    assignee_id = db.Column(db.Integer, db.ForeignKey('users.id'))
    created_by = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    created_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))
    completed_at = db.Column(db.DateTime)
    # Ijrochi oxirgi marta tekshiruvga topshirgan vaqt. "Kechikkan" shu
    # vaqtga qarab: muddatida topshirilgan ish rahbar kech tasdiqlasa ham
    # kechikkan emas. Qaytarilganda saqlanadi, qayta topshirilganda yangilanadi.
    submitted_at = db.Column(db.DateTime)
    # Kim tasdiqladi (tugallangan deb qabul qildi). Qaytarilsa tozalanadi.
    approved_by = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=True)
    cancelled_at = db.Column(db.DateTime)
    cancel_reason = db.Column(db.Text, default='')

    creator = db.relationship('User', foreign_keys=[created_by], backref='created_tasks', lazy=True)
    approver = db.relationship('User', foreign_keys=[approved_by], lazy=True)
    team = db.relationship('Team', lazy=True)
    assignee = db.relationship('User', foreign_keys=[assignee_id], lazy=True)
    assignees = db.relationship('User', secondary=task_assignees, lazy=True)
    reports = db.relationship('TaskReport', backref='task', lazy=True, cascade='all, delete-orphan', order_by='TaskReport.created_at.desc()')
    attachments = db.relationship('TaskAttachment', backref='task', lazy=True, cascade='all, delete-orphan')

    @staticmethod
    def _naive(dt):
        return dt.replace(tzinfo=None) if dt is not None and dt.tzinfo else dt

    @property
    def is_overdue(self):
        """Kechikkan — muddat o'tgan, vazifa esa hali ishda (faol, jarayonda,
        qaytarilgan). Tekshiruvga topshirilgan yoki tugallangan vazifa
        ijrochi TOPSHIRGAN vaqtiga qarab baholanadi: muddatida topshirilgan
        ishni rahbar kech tasdiqlasa (yoki hali tasdiqlamagan bo'lsa) u
        kechikkan emas. Bekor qilingan vazifa kechikkan hisoblanmaydi."""
        if self.status == self.STATUS_CANCELLED or not self.deadline:
            return False
        dl = self._naive(self.deadline)
        if self.status in ('review', 'completed'):
            at = self.submitted_at
            if at is None and self.reports:
                # Eski vazifa (ustun kiritilishidan oldingi) — oxirgi hisobot vaqti
                at = self.reports[0].created_at
            if at is None:
                at = self.completed_at
            return at is not None and self._naive(at) > dl
        return datetime.utcnow() > dl

    @property
    def in_review(self):
        return self.status == 'review'

    def bucket(self):
        """Ro'yxat oynasi: active | review | overdue | completed | cancelled.
        Har vazifa faqat bittasiga tushadi. Tekshiruvga topshirilgani (kech
        topshirilgan bo'lsa ham) faqat "Tekshiruvda" turadi — ijrochi ishini
        qilib bo'lgan, navbat rahbarda."""
        status = self.status or 'active'
        if self.in_review:
            return 'review'
        if status in self.ACTIVE_STATUSES:
            return 'overdue' if self.is_overdue else 'active'
        return status

    def to_dict(self):
        return {
            'id': self.id,
            'name': self.name,
            'description': self.description,
            'status': self.status,
            'start_date': self.start_date.isoformat() if self.start_date else None,
            'deadline': self.deadline.isoformat() if self.deadline else None,
            'team_id': self.team_id,
            'team_name': self.team.name if self.team else None,
            'team_members': [{'id': m.id, 'full_name': m.full_name, 'position': m.position or ''} for m in self.team.members] if self.team else [],
            'assignee_id': self.assignee_id,
            'assignee_name': self.assignee.full_name if self.assignee else None,
            'assignees': [{'id': a.id, 'full_name': a.full_name, 'position': a.position or ''} for a in self.assignees],
            'created_by': self.created_by,
            'creator_name': self.creator.full_name if self.creator else None,
            'created_at': self.created_at.isoformat() if self.created_at else None,
            'completed_at': self.completed_at.isoformat() if self.completed_at else None,
            'submitted_at': self.submitted_at.isoformat() if self.submitted_at else None,
            'approved_by': self.approved_by,
            'approver_name': self.approver.full_name if self.approver else None,
            'cancelled_at': self.cancelled_at.isoformat() if self.cancelled_at else None,
            'cancel_reason': self.cancel_reason or '',
            'is_overdue': self.is_overdue,
            'reports': [r.to_dict() for r in self.reports],
            'attachments': [a.to_dict() for a in self.attachments],
        }

    def to_list_dict(self):
        return {
            'id': self.id,
            'name': self.name,
            'status': self.status,
            'start_date': self.start_date.isoformat() if self.start_date else None,
            'deadline': self.deadline.isoformat() if self.deadline else None,
            'completed_at': self.completed_at.isoformat() if self.completed_at else None,
            'submitted_at': self.submitted_at.isoformat() if self.submitted_at else None,
            'approver_name': self.approver.full_name if self.approver else None,
            'cancelled_at': self.cancelled_at.isoformat() if self.cancelled_at else None,
            'team_name': self.team.name if self.team else None,
            'assignee_id': self.assignee_id,
            'assignee_name': self.assignee.full_name if self.assignee else None,
            'assignee_ids': [a.id for a in self.assignees],
            'assignee_names': [a.full_name for a in self.assignees],
            'created_by': self.created_by,
            'creator_name': self.creator.full_name if self.creator else None,
            'is_overdue': self.is_overdue,
            'report_count': len(self.reports),
        }


class TaskAttachment(db.Model):
    __tablename__ = 'task_attachments'

    id = db.Column(db.Integer, primary_key=True)
    task_id = db.Column(db.Integer, db.ForeignKey('tasks.id'), nullable=False)
    filename = db.Column(db.String(255), nullable=False)
    original_name = db.Column(db.String(255), nullable=False)
    file_size = db.Column(db.Integer)
    uploaded_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))

    def to_dict(self):
        return {
            'id': self.id,
            'task_id': self.task_id,
            'filename': self.filename,
            'original_name': self.original_name,
            'file_size': self.file_size,
            'download_url': f'/tasks/files/{self.filename}',
        }


class TaskReport(db.Model):
    __tablename__ = 'task_reports'

    id = db.Column(db.Integer, primary_key=True)
    task_id = db.Column(db.Integer, db.ForeignKey('tasks.id'), nullable=False)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    content = db.Column(db.Text, nullable=False)
    created_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))

    user = db.relationship('User', lazy=True)
    files = db.relationship('ReportAttachment', backref='task_report',
                            primaryjoin='TaskReport.id == ReportAttachment.task_report_id', lazy=True)

    def to_dict(self):
        return {
            'id': self.id,
            'task_id': self.task_id,
            'user_id': self.user_id,
            'user_name': self.user.full_name if self.user else None,
            'user_position': self.user.position if self.user else None,
            'content': self.content,
            'created_at': self.created_at.isoformat() if self.created_at else None,
            'files': [f.to_dict() for f in self.files],
        }


class DeviceToken(db.Model):
    """Mobil qurilmaning FCM registratsiya tokeni.

    Bitta xodimda bir nechta qurilma bo'lishi mumkin, shuning uchun user_id
    bo'yicha ko'plik. `token` esa global unique — qurilma boshqa hisobga kirsa
    token o'sha yozuvda yangi egasiga ko'chiriladi (nusxa yaratilmaydi), aks
    holda eski egasining xabari begona telefonga tushib qolardi.
    """
    __tablename__ = 'device_tokens'

    PLATFORMS = ('android', 'ios', 'web')

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id', ondelete='CASCADE'),
                        nullable=False)
    token = db.Column(db.Text, nullable=False, unique=True)
    platform = db.Column(db.String(20), default='android')
    device_info = db.Column(db.String(255), default='')  # model/OS — diagnostika uchun
    is_active = db.Column(db.Boolean, default=True)
    created_at = db.Column(db.DateTime, default=utc_naive_now)
    last_used_at = db.Column(db.DateTime, default=utc_naive_now)

    # Yagona so'rov shakli: "shu xodimlarning faol token'lari"
    __table_args__ = (
        db.Index('idx_device_tokens_user_active', 'user_id', 'is_active'),
    )

    user = db.relationship('User', foreign_keys=[user_id], lazy=True)

    def to_dict(self):
        return {
            'id': self.id,
            'user_id': self.user_id,
            'platform': self.platform or 'android',
            'device_info': self.device_info or '',
            'is_active': bool(self.is_active),
            # Token to'liq qaytarilmaydi — faqat oxirgi 8 belgi (qurilmani ajratish uchun)
            'token_tail': (self.token or '')[-8:],
            'created_at': self.created_at.isoformat() if self.created_at else None,
            'last_used_at': self.last_used_at.isoformat() if self.last_used_at else None,
        }


class Notification(db.Model):
    """Xodimga yuborilgan bildirishnoma (mobil ilovadagi "Bildirishnomalar" ro'yxati).

    Push yuborilishidan qat'i nazar shu yerda saqlanadi — telefon o'chiq bo'lsa
    yoki token eskirgan bo'lsa ham xabar yo'qolmaydi, ilova ochilganda ko'rinadi.
    """
    __tablename__ = 'notifications'

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id', ondelete='CASCADE'),
                        nullable=False)

    event = db.Column(db.String(50), nullable=False)
    # task_assigned | task_review | task_completed | task_returned |
    # stage_assigned | interactive_assigned | interactive_review | ...

    title = db.Column(db.String(255), nullable=False)
    body = db.Column(db.Text, default='')

    entity_type = db.Column(db.String(50), default='')   # task | project_stage | interactive_request
    entity_id = db.Column(db.Integer, nullable=True)

    # Ilova ekranga o'tishi uchun qo'shimcha maydonlar (deadline, project_id, ...)
    data = db.Column(db.JSON, default=dict)

    actor_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=True)
    actor_name = db.Column(db.String(255), default='')

    is_read = db.Column(db.Boolean, default=False)
    read_at = db.Column(db.DateTime)
    created_at = db.Column(db.DateTime, default=utc_naive_now)

    actor = db.relationship('User', foreign_keys=[actor_id], lazy='joined')

    # Jadval tez o'sadi, shuning uchun indekslar aynan ikkita so'rovga moslangan:
    #   ro'yxat        — user_id bo'yicha filtr + sana bo'yicha teskari tartib
    #   unread-count   — user_id + is_read
    # Alohida `is_read` indeksi foydasiz bo'lardi: unda atigi ikki xil qiymat bor.
    __table_args__ = (
        db.Index('idx_notifications_user_created', 'user_id', created_at.desc()),
        db.Index('idx_notifications_user_unread', 'user_id', 'is_read'),
    )

    def to_dict(self):
        return {
            'id': self.id,
            'user_id': self.user_id,
            'event': self.event,
            'title': self.title,
            'body': self.body or '',
            'entity_type': self.entity_type or '',
            'entity_id': self.entity_id,
            'data': self.data or {},
            'actor_id': self.actor_id,
            'actor_name': self.actor_name or (self.actor.full_name if self.actor else ''),
            'is_read': bool(self.is_read),
            'read_at': self.read_at.isoformat() if self.read_at else None,
            'created_at': self.created_at.isoformat() if self.created_at else None,
        }


class ReportAttachment(db.Model):
    __tablename__ = 'report_attachments'

    id = db.Column(db.Integer, primary_key=True)
    report_id = db.Column(db.Integer, db.ForeignKey('daily_reports.id'))
    task_report_id = db.Column(db.Integer, db.ForeignKey('task_reports.id'))
    filename = db.Column(db.String(255), nullable=False)
    original_name = db.Column(db.String(255), nullable=False)
    file_size = db.Column(db.Integer)
    uploaded_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))

    def to_dict(self):
        return {
            'id': self.id,
            'report_id': self.report_id,
            'filename': self.filename,
            'original_name': self.original_name,
            'file_size': self.file_size,
            'download_url': f'/projects/report-files/{self.filename}',
        }


class TelegramLink(db.Model):
    """Xodim akkauntining Telegram chatiga ulanishi.

    Tashkilotda bitta umumiy bot bor (token .env'da). Xodim profil
    sahifasidagi bir martalik havola orqali botga "Start" bosadi — shu
    yerda uning chat_id'si yoziladi va bildirishnomalar botga ham boradi.
    Bitta xodim — bitta chat, bitta chat — bitta xodim.
    """
    __tablename__ = 'telegram_links'

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id', ondelete='CASCADE'),
                        nullable=False, unique=True)
    chat_id = db.Column(db.BigInteger, nullable=False, unique=True)
    username = db.Column(db.String(255), default='')
    first_name = db.Column(db.String(255), default='')
    is_active = db.Column(db.Boolean, default=True, nullable=False)
    linked_at = db.Column(db.DateTime, default=utc_naive_now)

    user = db.relationship('User', foreign_keys=[user_id], lazy='joined')

    def to_dict(self):
        return {
            'username': self.username or '',
            'first_name': self.first_name or '',
            'is_active': bool(self.is_active),
            'linked_at': self.linked_at.isoformat() + 'Z' if self.linked_at else None,
        }


class TelegramLinkCode(db.Model):
    """Ulash uchun bir martalik kod (t.me/<bot>?start=<code>), 15 daqiqa amal qiladi."""
    __tablename__ = 'telegram_link_codes'

    id = db.Column(db.Integer, primary_key=True)
    code = db.Column(db.String(64), nullable=False, unique=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id', ondelete='CASCADE'),
                        nullable=False, index=True)
    expires_at = db.Column(db.DateTime, nullable=False)
    used_at = db.Column(db.DateTime)


class TelegramChatState(db.Model):
    """Bot suhbatining kutilayotgan qadami (masalan "qaytarish sababini yozing").

    Bazada turadi — gunicorn'ning 4 ta worker'idan istalgani keyingi xabarni
    qabul qilishi mumkin, xotirada saqlansa holat yo'qolib qolardi.
    """
    __tablename__ = 'telegram_chat_states'

    chat_id = db.Column(db.BigInteger, primary_key=True)
    state = db.Column(db.String(50), nullable=False)
    data = db.Column(db.JSON, default=dict)
    updated_at = db.Column(db.DateTime, default=utc_naive_now, onupdate=utc_naive_now)


class MailAccount(db.Model):
    """Xodimning korporativ pochtasi (IMAP) — yangi xatlar Telegram'ga keladi.

    Parol ochiq saqlanmaydi: services/mail.py uni Fernet bilan shifrlaydi
    (kalit .env'dagi MAIL_ENCRYPTION_KEY yoki JWT_SECRET_KEY'dan hosil
    qilinadi). Parol noto'g'ri bo'lib qolsa (xodim pochtada almashtirgan)
    ulanish darhol to'xtatiladi — qayta-qayta urinish pochta akkauntini
    bloklab qo'ymasin.
    """
    __tablename__ = 'mail_accounts'

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id', ondelete='CASCADE'),
                        nullable=False, unique=True)
    email = db.Column(db.String(255), nullable=False)
    password_enc = db.Column(db.Text, nullable=False)
    is_active = db.Column(db.Boolean, default=True, nullable=False)
    uidvalidity = db.Column(db.BigInteger)
    last_uid = db.Column(db.BigInteger)
    # True — keyingi tekshiruvda o'qilmagan (UNSEEN) xatlar ham yuboriladi
    # (ulanganda va botdagi "📬 O'qilmaganlarni yuborish" tugmasida)
    send_unseen = db.Column(db.Boolean, default=True, nullable=False)
    last_checked_at = db.Column(db.DateTime)
    last_error = db.Column(db.Text, default='')
    created_at = db.Column(db.DateTime, default=utc_naive_now)

    user = db.relationship('User', foreign_keys=[user_id], lazy='joined')

    def to_dict(self):
        def iso(dt):
            return dt.isoformat() + 'Z' if dt else None
        return {
            'email': self.email,
            'is_active': bool(self.is_active),
            'last_checked_at': iso(self.last_checked_at),
            'last_error': self.last_error or '',
            'connected_at': iso(self.created_at),
        }


class MailMessage(db.Model):
    """Botga yuborilgan xat (to'liq matnni "Barchasini o'qish" uchun saqlab
    turadi). Eski yozuvlar vaqti-vaqti bilan tozalanadi."""
    __tablename__ = 'mail_messages'

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id', ondelete='CASCADE'),
                        nullable=False, index=True)
    uid = db.Column(db.BigInteger, nullable=False)
    sender = db.Column(db.String(500), default='')
    subject = db.Column(db.String(1000), default='')
    sent_at = db.Column(db.DateTime)
    body = db.Column(db.Text, default='')
    attachments = db.Column(db.JSON, default=list)
    created_at = db.Column(db.DateTime, default=utc_naive_now, index=True)
