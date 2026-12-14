"""Vietnamese Portal notices. Never write notice bodies to public state."""
import hashlib
import html
import re
from datetime import date, datetime, timedelta, timezone

VN = timezone(timedelta(hours=7))
SENSITIVE = re.compile(r'kỷ luật|cảnh báo|tai nạn|tang lễ|chia buồn|từ trần|thiên tai|bão|lũ lụt|khẩn|dịch bệnh|đình chỉ|buộc thôi học|lừa đảo|hỏa hoạn|truy điệu|mất tích')
TOPICS = [
    (r'học phí', '💸 HỌC PHÍ', (
        'Alo mẹ ơi, trường lại nhớ con rồi.',
        'Ví tao vừa đọc tiêu đề xong tự bật chế độ tiết kiệm pin.',
        'Tiền vào như điểm danh hộ, tiền ra có mặt đầy đủ.')),
    (r'đăng ký (?:môn|học phần)', '📚 ĐĂNG KÝ MÔN', (
        'Chúng mày chọn lớp đi, tao đứng đây cổ vũ cái Wi-Fi.',
        'Đội hình săn slot tập hợp! Đứa nào còn nhớ mật khẩu giơ tay.',
        'Đừng để môn tự chọn thành môn còn gì chọn đó nhé.')),
    (r'lịch thi|kỳ thi|thi cuối kỳ|thi giữa kỳ', '📝 LỊCH THI', (
        'Đã đến lúc đổi tên file “ôn sau” thành “ôn ngay”.',
        'Tao lo phần nhắc lịch, phần học chúng mày tự chia nhau nhé.',
        'Đứa nào mở slide ra thấy quen quen là có tiến triển rồi đấy.')),
    (r'học bù|dạy bù', '📚 HỌC BÙ', (
        'Hóa ra hôm được nghỉ là trường cho vay một buổi.',
        'Có những cuộc hẹn tưởng đã quên, hóa ra được xếp lại lịch.')),
    (r'nghỉ học|nghỉ tết|nghỉ lễ', '🎉 NGHỈ HỌC', (
        'Cuối cùng cũng có tin khiến cả nhóm đọc hết từ đầu đến cuối.',
        'Đọc kỹ ngày nghỉ rồi hẵng tắt báo thức nha chúng mày!')),
    (r'khảo sát', '📋 KHẢO SÁT', (
        'Đứa nào định bấm “để lát” thì lát là mấy giờ?',
        'Tao xin khảo sát nhanh xem có bao nhiêu đứa định để mai.')),
    (r'học bổng', '🏆 HỌC BỔNG', (
        'Mạnh dạn đọc điều kiện đi, biết đâu tới lượt nhóm mình khao trà sữa.',
        'Tao tìm thấy học bổng rồi, chúng mày tìm bảng điểm đi.')),
    (r'.', '🔔 THÔNG BÁO', (
        'Tao đọc tiêu đề rồi. Giờ tới lượt chúng mày đọc phần còn lại.',
        'Điểm danh nhẹ mấy đứa đọc tin bằng thanh thông báo.',
        'Tao tha tin về tận nhóm rồi, bấm vào đọc giúp tao cái nào.',
        'Đọc xong rồi thả tim để tao biết nhóm này vẫn còn người thật.')),
]


def clean(value):
    return ' '.join(html.unescape(re.sub('<[^>]*>', ' ', str(value or ''))).split())


def topic(item):
    title = clean(item['title']).lower()
    if SENSITIVE.search(title + ' ' + clean(item['summary']).lower()):
        return '📢 THÔNG BÁO', ''
    for pattern, label, lines in TOPICS:
        if re.search(pattern, title):
            # Stable across retries so partial delivery can resume.
            seed = hashlib.sha256(str(item['id']).encode()).digest()
            return label, lines[int.from_bytes(seed[:4], 'big') % len(lines)]
    return '📢 THÔNG BÁO', ''


CLOCK = r'(?:[01]?\d|2[0-3])(?:[:h][0-5]\d|h| giờ)'
DAY = r'(?P<day>\d{1,2})(?P<sep>[/.-])(?P<month>\d{1,2})(?P=sep)(?P<year>20\d{2})\b'
DUE = re.compile(
    r'\b(?:hạn cuối(?: cùng)?|chậm nhất|hạn (?:đăng ký|nộp|đóng|chót)|hết hạn|deadline|đến hết|trước (?=\d{1,2}[:h]|ngày ))'
    r'\s*(?:là|đến)?\s*[:\-]?\s*(?:trước |vào |hết )?(?:lúc )?'
    rf'(?:(?P<time>{CLOCK})\s*,?\s*)?(?:ngày )?{DAY}'
    rf'(?:\s*[,(-]?\s*(?:lúc )?(?P<after>{CLOCK}))?', re.I)


def deadline(item):
    text = clean(item['title']) + ' | ' + clean(item['summary'])
    if re.search(r'hủy|huỷ|tạm hoãn|tạm dừng|không còn áp dụng', text, re.I):
        return None
    found = set()
    for match in DUE.finditer(text):
        try:
            day = date(*(int(match[k]) for k in ('year', 'month', 'day')))
        except ValueError:
            return None
        found.add((day, match['time'] or match['after'] or ''))
    return found.pop() if len(found) == 1 else None


def display(due):
    return f'{due[0]:%d/%m/%Y} {due[1]}'.strip()


def notice(item, today):
    label, joke = topic(item)
    due = deadline(item)
    text = (f"{label} | TDTU PORTAL\n\n📌 {item['title']}\n📅 {item['date']}"
            f"\n\n{item['summary'] or ''}")
    if due and due[0] >= today:
        when = 'Hạn ngày mai' if due[0] == today + timedelta(days=1) else 'Hạn cuối'
        text += f'\n\n⏰ {when}: {display(due)}'
    text += f"\n\n🔗 {item['link']}"
    return text + ('\n\n━━━━━━━━━━\n🤖 ' + joke if joke else '')


def reminders(items, ledger, today):
    pending = ledger.setdefault('deadlines', {})
    tomorrow = today + timedelta(days=1)
    current = {str(i['id']): i for i in items}
    for key, item in current.items():
        due = deadline(item)
        if due and due[0] >= tomorrow:
            pending[key] = due[0].isoformat()
        else:
            pending.pop(key, None)
    for key, value in list(pending.items()):
        if value < tomorrow.isoformat():
            del pending[key]
        elif value == tomorrow.isoformat():
            item = current.get(key)
            if item:
                title = clean(item['title'])[:240]
                link = item['link']
                when = display(deadline(item))
                joke = '\n\n🤖 Tao nhắc hôm nay để mai chúng mày khỏi hỏi “sao không ai nhắc?”.' if topic(item)[1] else ''
            elif key.isdecimal():
                title = f'Thông báo #{key} (kiểm tra lại hạn trong tin gốc)'
                link = f'https://studentnews.tdtu.edu.vn/ThongBao/Detail/{key}'
                when = f'{tomorrow:%d/%m/%Y}'
                joke = ''
            else:
                continue
            yield key, f'⏰ HẠN NGÀY MAI • {when}\n\n📌 {title}\n🔗 {link}{joke}'


def latest(items):
    def order(item):
        raw = str(item['date'])
        for fmt in ('%d/%m/%Y', '%Y-%m-%d', '%d-%m-%Y'):
            try:
                day = datetime.strptime(raw[:10], fmt).date()
                break
            except ValueError:
                day = date.min
        return day, int(item['id'])
    return max(items, key=order)
