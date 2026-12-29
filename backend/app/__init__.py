from flask import Flask
from flask_sqlalchemy import SQLAlchemy
from flask_jwt_extended import JWTManager
from flask_cors import CORS
from werkzeug.security import generate_password_hash

db = SQLAlchemy()
jwt = JWTManager()


def create_app(init_db=True):
    app = Flask(__name__)
    app.config.from_object('app.config.Config')

    db.init_app(app)
    jwt.init_app(app)
    CORS(app)

    # Rol/bo'lim token ichidan emas, bazadan olinadi; bloklangan xodimning
    # tokeni darhol ishlamay qoladi (utils.sync_claims_from_db).
    @jwt.token_verification_loader
    def _verify_claims(_jwt_header, jwt_data):
        from app.utils import sync_claims_from_db
        return sync_claims_from_db(jwt_data)

    @jwt.token_verification_failed_loader
    def _claims_failed(_jwt_header, _jwt_data):
        # 401 — frontend shu kod bo'yicha sessiyani tozalab login'ga qaytaradi
        from flask import jsonify
        return jsonify({'error': "Sessiya yaroqsiz — qayta kiring"}), 401

    @app.errorhandler(413)
    def _too_large(_e):
        from flask import jsonify
        limit_mb = app.config['MAX_CONTENT_LENGTH'] // (1024 * 1024)
        return jsonify({'error': f"Fayl hajmi juda katta (ko'pi bilan {limit_mb} MB)"}), 413

    from app.routes.auth import auth_bp
    from app.routes.users import users_bp
    from app.routes.teams import teams_bp
    from app.routes.projects import projects_bp
    from app.routes.tasks import tasks_bp
    from app.routes.stats import stats_bp
    from app.routes.departments import departments_bp
    from app.routes.divisions import divisions_bp
    from app.routes.permissions import permissions_bp
    from app.routes.interactive_services import interactive_bp
    from app.routes.interactive_requests import interactive_public_bp, interactive_req_bp
    from app.routes import interactive_stats  # noqa: F401 — statistika/eksport route'larini interactive_req_bp ga qo'shadi
    from app.routes.audit import audit_bp
    from app.routes.reminders import reminders_bp
    from app.routes.work_logs import work_logs_bp
    from app.routes.vacations import vacations_bp
    from app.routes.notifications import notifications_bp
    from app.routes.employee_reports import employee_reports_bp
    from app.routes.telegram import telegram_bp
    from app.routes.mail import mail_bp

    # Import qilinishi shart: push navbatini commit'ga ulaydigan SQLAlchemy
    # hodisa tinglovchilari shu modulda ro'yxatdan o'tadi.
    from app.services import notifications as _notification_service  # noqa: F401
    from app.services import firebase as _firebase
    _firebase.check_config(app)

    app.register_blueprint(auth_bp, url_prefix='/api/auth')
    app.register_blueprint(users_bp, url_prefix='/api/users')
    app.register_blueprint(teams_bp, url_prefix='/api/teams')
    app.register_blueprint(projects_bp, url_prefix='/api/projects')
    app.register_blueprint(tasks_bp, url_prefix='/api/tasks')
    app.register_blueprint(stats_bp, url_prefix='/api/stats')
    app.register_blueprint(departments_bp, url_prefix='/api/departments')
    app.register_blueprint(divisions_bp, url_prefix='/api/divisions')
    app.register_blueprint(permissions_bp, url_prefix='/api/permissions')
    app.register_blueprint(interactive_bp, url_prefix='/api/interactive')
    app.register_blueprint(interactive_public_bp, url_prefix='/api/public/interactive')
    app.register_blueprint(interactive_req_bp, url_prefix='/api/interactive-requests')
    app.register_blueprint(audit_bp, url_prefix='/api/audit-logs')
    app.register_blueprint(reminders_bp, url_prefix='/api/reminders')
    app.register_blueprint(work_logs_bp, url_prefix='/api/work-logs')
    app.register_blueprint(vacations_bp, url_prefix='/api/vacations')
    app.register_blueprint(notifications_bp, url_prefix='/api/notifications')
    app.register_blueprint(employee_reports_bp, url_prefix='/api/employee-reports')
    app.register_blueprint(telegram_bp, url_prefix='/api/telegram')
    app.register_blueprint(mail_bp, url_prefix='/api/mail')

    # Telegram webhook'i har worker'da birinchi so'rovda fon oqimida
    # o'rnatiladi (token bo'lmasa — hech narsa qilinmaydi)
    @app.before_request
    def _telegram_setup():
        from app.services import telegram as _tg
        _tg.ensure_setup(app)

    # Jadval/migratsiya/boshlang'ich admin. Telegram poller kabi yordamchi
    # jarayonlar init_db=False bilan chaqiradi — migratsiyani backend bilan
    # bir vaqtda ikkinchi marta ishga tushirmasin.
    if init_db:
        _init_database(app)

    return app


def _init_database(app):
    with app.app_context():
        from app.models import User
        db.create_all()

        migrations = [
            "ALTER TABLE project_stages ADD COLUMN IF NOT EXISTS deadline TIMESTAMP",
            "ALTER TABLE project_stages ADD COLUMN IF NOT EXISTS start_date TIMESTAMP",
            "ALTER TABLE project_stages ADD COLUMN IF NOT EXISTS team_id INTEGER REFERENCES teams(id)",
            "ALTER TABLE projects ADD COLUMN IF NOT EXISTS start_date TIMESTAMP",
            "ALTER TABLE project_stages ADD COLUMN IF NOT EXISTS assignee_id INTEGER REFERENCES users(id)",
            "ALTER TABLE report_attachments ALTER COLUMN report_id DROP NOT NULL",
            "ALTER TABLE report_attachments ADD COLUMN IF NOT EXISTS task_report_id INTEGER REFERENCES task_reports(id)",
            "ALTER TABLE users ALTER COLUMN login DROP NOT NULL",
            "ALTER TABLE users ALTER COLUMN password_hash DROP NOT NULL",
            "ALTER TABLE users ADD COLUMN IF NOT EXISTS registration_token VARCHAR(64) UNIQUE",
            "ALTER TABLE users ADD COLUMN IF NOT EXISTS division_id INTEGER REFERENCES divisions(id)",
            "ALTER TABLE users ADD COLUMN IF NOT EXISTS department_id INTEGER REFERENCES departments(id)",
            "ALTER TABLE teams ADD COLUMN IF NOT EXISTS created_by INTEGER REFERENCES users(id)",
            "ALTER TABLE teams ADD COLUMN IF NOT EXISTS department_id INTEGER REFERENCES departments(id)",
            "ALTER TABLE teams ADD COLUMN IF NOT EXISTS division_id INTEGER REFERENCES divisions(id)",
            "ALTER TABLE divisions ADD COLUMN IF NOT EXISTS is_service_provider BOOLEAN DEFAULT FALSE",
            "ALTER TABLE divisions ADD COLUMN IF NOT EXISTS service_api_key VARCHAR(64)",
            "CREATE TABLE IF NOT EXISTS service_departments (id SERIAL PRIMARY KEY, name TEXT NOT NULL, created_at TIMESTAMP DEFAULT NOW())",
            "CREATE TABLE IF NOT EXISTS service_types (id SERIAL PRIMARY KEY, department_id INTEGER NOT NULL REFERENCES service_departments(id) ON DELETE CASCADE, name TEXT NOT NULL, created_at TIMESTAMP DEFAULT NOW())",
            "CREATE INDEX IF NOT EXISTS idx_service_types_dept ON service_types(department_id)",
            """CREATE TABLE IF NOT EXISTS interactive_requests (
                id SERIAL PRIMARY KEY,
                tracking_id VARCHAR(32) UNIQUE NOT NULL,
                phone_num VARCHAR(30) NOT NULL,
                tabel_num VARCHAR(50) NOT NULL,
                department_id INTEGER NOT NULL REFERENCES service_departments(id),
                type_id INTEGER NOT NULL REFERENCES service_types(id),
                comment TEXT DEFAULT '',
                status VARCHAR(20) DEFAULT 'new',
                assigned_to INTEGER REFERENCES users(id),
                assigned_by INTEGER REFERENCES users(id),
                result_note TEXT DEFAULT '',
                reject_reason TEXT DEFAULT '',
                created_at TIMESTAMP DEFAULT NOW(),
                assigned_at TIMESTAMP,
                started_at TIMESTAMP,
                completed_at TIMESTAMP
            )""",
            "CREATE INDEX IF NOT EXISTS idx_ireq_status ON interactive_requests(status)",
            "CREATE INDEX IF NOT EXISTS idx_ireq_dept ON interactive_requests(department_id)",
            "CREATE INDEX IF NOT EXISTS idx_ireq_assigned ON interactive_requests(assigned_to)",
            "CREATE INDEX IF NOT EXISTS idx_ireq_created ON interactive_requests(created_at)",
            """CREATE TABLE IF NOT EXISTS interactive_request_history (
                id SERIAL PRIMARY KEY,
                request_id INTEGER NOT NULL REFERENCES interactive_requests(id) ON DELETE CASCADE,
                status VARCHAR(20) NOT NULL,
                actor_id INTEGER REFERENCES users(id),
                actor_name VARCHAR(255) DEFAULT '',
                note TEXT DEFAULT '',
                created_at TIMESTAMP DEFAULT NOW()
            )""",
            "CREATE INDEX IF NOT EXISTS idx_ireq_hist_req ON interactive_request_history(request_id)",
            # M2M — bir arizada bir nechta xizmat turi
            """CREATE TABLE IF NOT EXISTS interactive_request_types (
                request_id INTEGER NOT NULL REFERENCES interactive_requests(id) ON DELETE CASCADE,
                type_id INTEGER NOT NULL REFERENCES service_types(id),
                PRIMARY KEY (request_id, type_id)
            )""",
            # Eski `type_id` maydonini backfill qilamiz (agar mavjud bo'lsa)
            """INSERT INTO interactive_request_types (request_id, type_id)
                SELECT id, type_id FROM interactive_requests
                WHERE type_id IS NOT NULL
                ON CONFLICT DO NOTHING""",
            "ALTER TABLE interactive_requests ALTER COLUMN type_id DROP NOT NULL",
            "ALTER TABLE interactive_requests ADD COLUMN IF NOT EXISTS source VARCHAR(20) DEFAULT 'public'",
            "ALTER TABLE interactive_requests ADD COLUMN IF NOT EXISTS reviewed_by INTEGER REFERENCES users(id)",
            "ALTER TABLE interactive_requests ADD COLUMN IF NOT EXISTS submitted_review_at TIMESTAMP",
            "ALTER TABLE interactive_requests ADD COLUMN IF NOT EXISTS return_count INTEGER DEFAULT 0",
            "CREATE INDEX IF NOT EXISTS idx_ireq_tabel ON interactive_requests(tabel_num)",
            "ALTER TABLE interactive_requests ADD COLUMN IF NOT EXISTS full_name TEXT DEFAULT ''",
            "ALTER TABLE interactive_requests ADD COLUMN IF NOT EXISTS position TEXT DEFAULT ''",
            "ALTER TABLE interactive_requests ADD COLUMN IF NOT EXISTS division TEXT DEFAULT ''",
            """CREATE TABLE IF NOT EXISTS reminders (
                id SERIAL PRIMARY KEY,
                user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                remind_date DATE NOT NULL,
                message TEXT NOT NULL,
                is_completed BOOLEAN DEFAULT FALSE,
                completed_at TIMESTAMP,
                created_at TIMESTAMP DEFAULT NOW(),
                updated_at TIMESTAMP DEFAULT NOW()
            )""",
            "CREATE INDEX IF NOT EXISTS idx_reminders_user_date ON reminders(user_id, remind_date)",
            "CREATE INDEX IF NOT EXISTS idx_reminders_completed ON reminders(is_completed)",
            # Audit log
            """CREATE TABLE IF NOT EXISTS audit_logs (
                id SERIAL PRIMARY KEY,
                user_id INTEGER REFERENCES users(id),
                user_name VARCHAR(255) DEFAULT '',
                user_role VARCHAR(30) DEFAULT '',
                action VARCHAR(50) NOT NULL,
                entity_type VARCHAR(80) NOT NULL,
                entity_id INTEGER,
                entity_label TEXT DEFAULT '',
                details TEXT DEFAULT '',
                ip_address VARCHAR(50) DEFAULT '',
                created_at TIMESTAMP DEFAULT NOW()
            )""",
            "CREATE INDEX IF NOT EXISTS idx_audit_user ON audit_logs(user_id)",
            "CREATE INDEX IF NOT EXISTS idx_audit_entity ON audit_logs(entity_type, entity_id)",
            "CREATE INDEX IF NOT EXISTS idx_audit_action ON audit_logs(action)",
            "CREATE INDEX IF NOT EXISTS idx_audit_created ON audit_logs(created_at DESC)",
            """CREATE TABLE IF NOT EXISTS reminder_attachments (
                id SERIAL PRIMARY KEY,
                reminder_id INTEGER NOT NULL REFERENCES reminders(id) ON DELETE CASCADE,
                filename VARCHAR(255) NOT NULL,
                original_name VARCHAR(255) NOT NULL,
                file_size INTEGER,
                uploaded_at TIMESTAMP DEFAULT NOW()
            )""",
            "CREATE INDEX IF NOT EXISTS idx_reminder_att_rid ON reminder_attachments(reminder_id)",
            """CREATE TABLE IF NOT EXISTS work_logs (
                id SERIAL PRIMARY KEY,
                user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                work_date DATE NOT NULL,
                content TEXT NOT NULL,
                project_id INTEGER REFERENCES projects(id) ON DELETE SET NULL,
                task_id INTEGER REFERENCES tasks(id) ON DELETE SET NULL,
                created_at TIMESTAMP DEFAULT NOW(),
                updated_at TIMESTAMP DEFAULT NOW()
            )""",
            "CREATE INDEX IF NOT EXISTS idx_work_logs_user_date ON work_logs(user_id, work_date)",
            "ALTER TABLE work_logs ADD COLUMN IF NOT EXISTS interactive_request_id INTEGER REFERENCES interactive_requests(id) ON DELETE SET NULL",
            "ALTER TABLE work_logs ADD COLUMN IF NOT EXISTS status VARCHAR(20) DEFAULT 'pending'",
            "ALTER TABLE work_logs ADD COLUMN IF NOT EXISTS approved_by INTEGER REFERENCES users(id)",
            "ALTER TABLE work_logs ADD COLUMN IF NOT EXISTS approved_at TIMESTAMP",
            "ALTER TABLE work_logs ADD COLUMN IF NOT EXISTS return_reason TEXT DEFAULT ''",
            "CREATE INDEX IF NOT EXISTS idx_work_logs_status ON work_logs(status)",
            # Kunlik hisobot yuritish olib tashlandi — har yozuvdan vazifa
            # yasaladi (quyida, services/work_log_migration.py); bu ustun
            # qaysi vazifaga aylanganini belgilaydi (tashqi kalitsiz)
            "ALTER TABLE work_logs ADD COLUMN IF NOT EXISTS migrated_task_id INTEGER",
            "ALTER TABLE reminders ADD COLUMN IF NOT EXISTS notify_interval INTEGER DEFAULT 1440",
            "ALTER TABLE reminders ADD COLUMN IF NOT EXISTS last_notified_at TIMESTAMP",
            # multi_type ilgari kodda qattiq yozilgan edi (MULTI_TYPE_DEPARTMENT_IDS={4}) —
            # endi bo'lim xususiyati. Backfill FAQAT ustun birinchi marta yaratilganda
            # bajariladi, aks holda admin o'chirgan sozlama har restartda qayta yoqilardi.
            """DO $$
            BEGIN
                IF NOT EXISTS (
                    SELECT 1 FROM information_schema.columns
                    WHERE table_name = 'service_departments' AND column_name = 'multi_type'
                ) THEN
                    ALTER TABLE service_departments
                        ADD COLUMN multi_type BOOLEAN DEFAULT FALSE NOT NULL;
                    UPDATE service_departments SET multi_type = TRUE WHERE id = 4;
                END IF;
            END $$;""",
            """CREATE TABLE IF NOT EXISTS vacations (
                id SERIAL PRIMARY KEY,
                user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                type VARCHAR(20) NOT NULL,
                from_date DATE NOT NULL,
                to_date DATE NOT NULL,
                note TEXT DEFAULT '',
                granted_by INTEGER NOT NULL REFERENCES users(id),
                created_at TIMESTAMP DEFAULT NOW()
            )""",
            "CREATE INDEX IF NOT EXISTS idx_vacations_user_range ON vacations(user_id, from_date, to_date)",
            "ALTER TABLE users ADD COLUMN IF NOT EXISTS email VARCHAR(255)",
            "ALTER TABLE users ADD COLUMN IF NOT EXISTS phone VARCHAR(50)",
            "ALTER TABLE users ALTER COLUMN department SET DEFAULT ''",
            # Obyekti o'chirilgan bildirishnomalarni tozalash. `notifications`
            # bir nechta jadvalga ishora qiladi (task/project_stage/
            # interactive_request), shuning uchun tashqi kalit va kaskad yo'q.
            # Endi o'chirish endpointlari o'zi tozalaydi, bu esa avvaldan
            # qolganlarni olib tashlaydi va xavfsizlik to'ri bo'lib qoladi.
            """DELETE FROM notifications WHERE entity_type = 'task'
                AND entity_id IS NOT NULL
                AND NOT EXISTS (SELECT 1 FROM tasks t WHERE t.id = entity_id)""",
            """DELETE FROM notifications WHERE entity_type = 'project_stage'
                AND entity_id IS NOT NULL
                AND NOT EXISTS (SELECT 1 FROM project_stages s WHERE s.id = entity_id)""",
            """DELETE FROM notifications WHERE entity_type = 'interactive_request'
                AND entity_id IS NOT NULL
                AND NOT EXISTS (SELECT 1 FROM interactive_requests r WHERE r.id = entity_id)""",
            # Rol ↔ sahifa matritsasi. Bo'sh jadval = utils.DEFAULT_ROLE_PAGES,
            # ya'ni avvalgi qattiq yozilgan ko'rinish. Bosh Administrator
            # /roles sahifasidan o'zgartirgandagina yozuv paydo bo'ladi.
            """CREATE TABLE IF NOT EXISTS role_pages (
                id SERIAL PRIMARY KEY,
                role VARCHAR(30) NOT NULL,
                page VARCHAR(50) NOT NULL,
                allowed BOOLEAN NOT NULL DEFAULT TRUE,
                updated_at TIMESTAMP DEFAULT NOW(),
                CONSTRAINT uq_role_pages_role_page UNIQUE (role, page)
            )""",
            "CREATE INDEX IF NOT EXISTS idx_role_pages_role ON role_pages(role)",
            # Alohida xodimga berilgan ruxsat — roldagi qiymat ustidan ustunlik
            # qiladi. Yozuv bo'lmasa rol qiymati ishlaydi.
            """CREATE TABLE IF NOT EXISTS user_pages (
                id SERIAL PRIMARY KEY,
                user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                page VARCHAR(50) NOT NULL,
                allowed BOOLEAN NOT NULL DEFAULT TRUE,
                updated_at TIMESTAMP DEFAULT NOW(),
                CONSTRAINT uq_user_pages_user_page UNIQUE (user_id, page)
            )""",
            "CREATE INDEX IF NOT EXISTS idx_user_pages_user ON user_pages(user_id)",
            # Loyihani yakunlash / bekor qilish
            "ALTER TABLE projects ADD COLUMN IF NOT EXISTS completed_at TIMESTAMP",
            "ALTER TABLE projects ADD COLUMN IF NOT EXISTS cancelled_at TIMESTAMP",
            "ALTER TABLE projects ADD COLUMN IF NOT EXISTS cancel_reason TEXT DEFAULT ''",
            # Eski "to'xtatilgan" holat endi "nofaol" deb ataladi
            "UPDATE projects SET status = 'inactive' WHERE status = 'on_hold'",
            # Yakunlangan eski loyihalarga taxminiy yakunlanish sanasi —
            # oxirgi bosqich tasdiqlangan vaqt (saralashda bo'sh ustun qolmasin)
            """UPDATE projects p SET completed_at = (
                    SELECT MAX(s.completed_at) FROM project_stages s WHERE s.project_id = p.id
                )
                WHERE p.status = 'completed' AND p.completed_at IS NULL""",
            # Vazifani kim tasdiqlagani. Avval faqat audit jurnalida qolardi —
            # tugallangan vazifalar uchun o'sha yerdan to'ldiriladi (faqat bo'sh
            # bo'lganlari, shuning uchun har restartda bezarar).
            "ALTER TABLE tasks ADD COLUMN IF NOT EXISTS approved_by INTEGER REFERENCES users(id)",
            """UPDATE tasks t SET approved_by = (
                    SELECT a.user_id FROM audit_logs a
                    WHERE a.entity_type = 'task' AND a.action = 'approve'
                      AND a.entity_id = t.id AND a.user_id IS NOT NULL
                    ORDER BY a.created_at DESC LIMIT 1)
                WHERE t.status = 'completed' AND t.approved_by IS NULL""",
            # Ichki bosqichni tamomlashda bajarilgan ish izohi va tamomlovchi
            "ALTER TABLE sub_stages ADD COLUMN IF NOT EXISTS result_note TEXT DEFAULT ''",
            "ALTER TABLE sub_stages ADD COLUMN IF NOT EXISTS completed_by INTEGER REFERENCES users(id)",
            # Vazifani bekor qilish
            "ALTER TABLE tasks ADD COLUMN IF NOT EXISTS cancelled_at TIMESTAMP",
            "ALTER TABLE tasks ADD COLUMN IF NOT EXISTS cancel_reason TEXT DEFAULT ''",
            # Ijrochi tekshiruvga topshirgan vaqt — "kechikkan" shunga qarab
            # hisoblanadi. Eski vazifalarga oxirgi hisobot vaqti (u bo'lmasa
            # tugallangan vaqt) yoziladi; bir marta, keyin NULL qolmaydi.
            "ALTER TABLE tasks ADD COLUMN IF NOT EXISTS submitted_at TIMESTAMP",
            """UPDATE tasks SET submitted_at = COALESCE(
                 (SELECT MAX(r.created_at) FROM task_reports r WHERE r.task_id = tasks.id),
                 completed_at)
               WHERE submitted_at IS NULL AND status IN ('review', 'completed')""",
            # Rol berishda qo'shimcha huquqlar (masalan "Loyihani tahrirlash")
            """CREATE TABLE IF NOT EXISTS admin_permissions (
                id SERIAL PRIMARY KEY,
                user_id INTEGER UNIQUE NOT NULL REFERENCES users(id),
                permissions JSON DEFAULT '[]',
                updated_at TIMESTAMP DEFAULT NOW()
            )""",
            # Rol ↔ qo'shimcha huquq matritsasi. Bo'sh jadval = hech bir rolga
            # qo'shimcha huquq berilmagan, ya'ni avvalgi xatti-harakat.
            """CREATE TABLE IF NOT EXISTS role_permissions (
                id SERIAL PRIMARY KEY,
                role VARCHAR(30) NOT NULL,
                permission VARCHAR(50) NOT NULL,
                allowed BOOLEAN NOT NULL DEFAULT TRUE,
                updated_at TIMESTAMP DEFAULT NOW(),
                CONSTRAINT uq_role_permissions_role_perm UNIQUE (role, permission)
            )""",
            "CREATE INDEX IF NOT EXISTS idx_role_permissions_role ON role_permissions(role)",
            # "Loyihalar" va "Vazifalar" yana alohida sahifa (ilgari boshqaruv
            # paneli ichida edi). Matritsasi yoki shaxsiy ruxsati oldin
            # saqlangan rol/xodimda bu sahifalar uchun yozuv yo'q — boshqaruv
            # paneli yoki yaratish sahifasi ochiq bo'lganlarga ochiladi, ya'ni
            # hech kim ro'yxatini yo'qotmaydi. Yozuv bor joyga tegilmaydi.
            """INSERT INTO role_pages (role, page, allowed, updated_at)
               SELECT rp.role, p.page,
                      BOOL_OR(rp.allowed AND rp.page IN ('dashboard', p.create_page)), NOW()
                 FROM role_pages rp
                CROSS JOIN (VALUES ('projects', 'create_project'),
                                   ('tasks', 'create_task')) AS p(page, create_page)
                GROUP BY rp.role, p.page
               ON CONFLICT (role, page) DO NOTHING""",
            """INSERT INTO user_pages (user_id, page, allowed, updated_at)
               SELECT up.user_id, p.page,
                      BOOL_OR(up.allowed AND up.page IN ('dashboard', p.create_page)), NOW()
                 FROM user_pages up
                CROSS JOIN (VALUES ('projects', 'create_project'),
                                   ('tasks', 'create_task')) AS p(page, create_page)
                GROUP BY up.user_id, p.page
               ON CONFLICT (user_id, page) DO NOTHING""",
            # O'qilmagan xatlarni yuborish belgisi. Ustun birinchi marta
            # qo'shilganda allaqachon ulangan qutilar uchun ham yoqiladi —
            # ularga o'qilmagan xatlar bir marta yuboriladi.
            """DO $$
            BEGIN
                IF EXISTS (SELECT 1 FROM information_schema.tables WHERE table_name = 'mail_accounts')
                   AND NOT EXISTS (
                    SELECT 1 FROM information_schema.columns
                    WHERE table_name = 'mail_accounts' AND column_name = 'send_unseen'
                ) THEN
                    ALTER TABLE mail_accounts ADD COLUMN send_unseen BOOLEAN DEFAULT TRUE NOT NULL;
                END IF;
            END $$;""",
            # Interaktiv ariza toifalari xodim bo'yicha ajratildi (rol berishda).
            # NULL — hali sozlanmagan, avvalgi xatti-harakat ishlaydi.
            "ALTER TABLE users ADD COLUMN IF NOT EXISTS interactive_categories JSON",
            # "Создание учётных записей" faqat API orqali keladi. Backfill faqat
            # ustun birinchi marta qo'shilganda — admin panelda o'zgartirilgan
            # sozlama har restartda qayta yozilmasin.
            """DO $$
            BEGIN
                IF NOT EXISTS (
                    SELECT 1 FROM information_schema.columns
                    WHERE table_name = 'service_departments' AND column_name = 'allow_walkin'
                ) THEN
                    ALTER TABLE service_departments
                        ADD COLUMN allow_walkin BOOLEAN DEFAULT TRUE NOT NULL;
                    UPDATE service_departments SET allow_walkin = FALSE
                        WHERE TRIM(name) = 'Создание учётных записей';
                END IF;
            END $$;""",
            # Bosh Administrator bitta qoladi: Buriyev Abdumalik — Axborot
            # xavfsizligi bo'limi rahbari. Bir martalik (audit yozuvi belgi
            # bo'ladi), keyinchalik rol berish oynasidagi o'zgarishga tegmaydi.
            """DO $$
            BEGIN
                IF NOT EXISTS (
                    SELECT 1 FROM audit_logs
                    WHERE entity_type = 'user' AND details LIKE '%migratsiya: bosh administrator bitta%'
                ) THEN
                    INSERT INTO audit_logs (user_name, user_role, action, entity_type,
                                            entity_id, entity_label, details, created_at)
                    SELECT 'Tizim', 'system', 'set_role', 'user', u.id, u.full_name,
                           'role=department_admin (migratsiya: bosh administrator bitta)', NOW()
                    FROM users u
                    WHERE u.role = 'superadmin' AND u.full_name LIKE 'Buriyev Abdumalik%';
                    UPDATE users u SET role = 'department_admin',
                        department_id = COALESCE(
                            (SELECT d.department_id FROM divisions d WHERE d.id = u.division_id),
                            u.department_id)
                    WHERE u.role = 'superadmin' AND u.full_name LIKE 'Buriyev Abdumalik%';
                END IF;
            END $$;""",
        ]
        # Har bir migratsiya o'z tranzaksiyasida bajariladi — bittasi xato bersa
        # keyingilariga ta'sir qilmasin. Ilgari umumiy commit edi, bir SQL rollback
        # bo'lsa PostgreSQL keyingi execute'larni ham rad etardi va ba'zi ustunlar
        # qo'shilmasdan qolardi (masalan project_stages.start_date).
        for sql in migrations:
            try:
                db.session.execute(db.text(sql))
                db.session.commit()
            except Exception as e:
                db.session.rollback()
                print(f"Migratsiya xatosi: {str(e)[:120]}")

        # Eski kunlik qo'shimcha hisobotlar → vazifa. Belgilanganlari qayta
        # yaratilmaydi, shuning uchun har restartda bezarar va tez.
        try:
            from app.services.work_log_migration import (
                accept_legacy_pending, migrate_work_logs_to_tasks,
            )
            # Tasdiqlash bosqichidan oldin yozilgan, 'pending' qolgan
            # hisobotlar — o'sha paytda tekshiruvsiz qabul qilingan edi
            accepted = accept_legacy_pending()
            if accepted:
                print(f"Eski tekshiruvsiz kunlik hisobotlar tasdiqlangan deb belgilandi: {accepted} ta")
            moved = migrate_work_logs_to_tasks()
            if moved:
                print(f"Kunlik hisobotlar vazifaga o'tkazildi: {moved} ta")
        except Exception as e:
            db.session.rollback()
            print(f"Kunlik hisobotlarni o'tkazishda xato: {str(e)[:160]}")

        if not User.query.filter(User.role.in_(['admin', 'superadmin'])).first():
            db.session.add(User(
                full_name='Buriyev Abdumalik Abdurahmatovich',
                department='Boshqaruv', tab_number='A001',
                login='admin2', password_hash=generate_password_hash('admin123'),
                plain_password='admin123', role='superadmin',
            ))
            db.session.add(User(
                full_name='Atajanov Islom',
                department='Boshqaruv', tab_number='A002',
                login='admin', password_hash=generate_password_hash('atajanov123'),
                plain_password='atajanov123', role='superadmin',
            ))
            db.session.commit()
            # Parollar log'ga yozilmaydi — ular faqat birinchi ishga tushirish
            # uchun, kirgandan keyin darhol almashtirilishi kerak
            print("Boshlang'ich superadminlar yaratildi: admin, admin2 — parollarni almashtiring")
        # Ilgari bu yerda har restartda `admin`/`admin2` loginlari qaytadan
        # superadmin qilinardi — Bosh Administrator ularning rolini atayin
        # pasaytirsa ham keyingi deploy'da tiklanib qolardi. Olib tashlandi.

        # Gunicorn `--preload` bilan ishga tushadi: create_app() master
        # process'da bajariladi va shu yergacha ochilgan PostgreSQL ulanishlari
        # pool'da qolib ketadi. Fork'dan keyin to'rtala worker o'sha bitta
        # soketni birga ishlatadi — protokol buziladi va so'rovlar bir-birining
        # javobini oladi ("PGRES_TUPLES_OK and no message from the libpq",
        # "Could not locate column in row", "This result object does not
        # return rows"). Shuning uchun import oxirida pool bo'shatiladi —
        # har bir worker fork'dan keyin o'z ulanishini ochadi.
        db.session.remove()
        db.engine.dispose()
