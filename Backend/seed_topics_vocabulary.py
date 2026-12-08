from app.database import SessionLocal
from app.models.topics import Topic
from app.models.vocabulary import Vocabulary
TOPICS={"Business":"Business operations","Office":"Office routines","Marketing":"Promotion and customers","Finance":"Money and budgets","Management":"Leadership and teams","Technology":"Digital tools","Programming":"Coding basics","Education":"Study and school","Communication":"Speaking and writing","Travel":"Trips and transport","Airport":"Airport procedures","Hotel":"Accommodation","Food & Drink":"Meals and ordering","Health":"Health and wellness","Shopping":"Buying and prices","Daily English":"Everyday vocabulary"}
# word, meaning, topic
WORDS=[("meeting","cuộc họp","Business"),("agenda","chương trình nghị sự","Business"),("contract","hợp đồng","Business"),("client","khách hàng","Business"),("profit","lợi nhuận","Business"),("deadline","hạn chót","Office"),("printer","máy in","Office"),("document","tài liệu","Office"),("schedule","lịch trình","Office"),("colleague","đồng nghiệp","Office"),("advertise","quảng cáo","Marketing"),("campaign","chiến dịch","Marketing"),("customer","khách hàng","Marketing"),("brand","thương hiệu","Marketing"),("survey","khảo sát","Marketing"),("budget","ngân sách","Finance"),("invoice","hóa đơn","Finance"),("expense","chi phí","Finance"),("payment","thanh toán","Finance"),("account","tài khoản","Finance"),("manage","quản lý","Management"),("leader","người lãnh đạo","Management"),("decision","quyết định","Management"),("goal","mục tiêu","Management"),("teamwork","làm việc nhóm","Management"),("device","thiết bị","Technology"),("software","phần mềm","Technology"),("network","mạng","Technology"),("password","mật khẩu","Technology"),("download","tải xuống","Technology"),("code","mã","Programming"),("function","hàm","Programming"),("variable","biến","Programming"),("debug","gỡ lỗi","Programming"),("database","cơ sở dữ liệu","Programming"),("lesson","bài học","Education"),("assignment","bài tập","Education"),("student","sinh viên","Education"),("exam","kỳ thi","Education"),("research","nghiên cứu","Education"),("message","tin nhắn","Communication"),("reply","trả lời","Communication"),("explain","giải thích","Communication"),("conversation","cuộc trò chuyện","Communication"),("introduce","giới thiệu","Communication"),("ticket","vé","Travel"),("luggage","hành lý","Travel"),("destination","điểm đến","Travel"),("journey","hành trình","Travel"),("reservation","đặt chỗ","Travel"),("boarding pass","thẻ lên máy bay","Airport"),("departure","khởi hành","Airport"),("arrival","đến nơi","Airport"),("gate","cổng lên máy bay","Airport"),("baggage","hành lý","Airport"),("reception","quầy lễ tân","Hotel"),("room service","dịch vụ phòng","Hotel"),("checkout","trả phòng","Hotel"),("guest","khách","Hotel"),("comfortable","thoải mái","Hotel"),("menu","thực đơn","Food & Drink"),("ingredient","nguyên liệu","Food & Drink"),("beverage","đồ uống","Food & Drink"),("delicious","ngon","Food & Drink"),("order","gọi món","Food & Drink"),("symptom","triệu chứng","Health"),("medicine","thuốc","Health"),("healthy","khỏe mạnh","Health"),("appointment","cuộc hẹn","Health"),("exercise","tập thể dục","Health"),("discount","giảm giá","Shopping"),("receipt","biên lai","Shopping"),("size","kích cỡ","Shopping"),("price","giá","Shopping"),("purchase","mua","Shopping"),("usually","thường thường","Daily English"),("perhaps","có lẽ","Daily English"),("available","có sẵn","Daily English"),("important","quan trọng","Daily English"),("improve","cải thiện","Daily English")]
def main():
 db=SessionLocal()
 try:
  tm={}
  for n,d in TOPICS.items():
   t=db.query(Topic).filter(Topic.name==n).first()
   if not t: t=Topic(name=n,description=d); db.add(t); db.flush()
   elif not t.description: t.description=d
   tm[n]=t
  added=linked=0
  for w,m,n in WORDS:
   v=db.query(Vocabulary).filter(Vocabulary.word.ilike(w)).first()
   if v:
    if v.topic_id is None: v.topic_id=tm[n].id; linked+=1
   else: db.add(Vocabulary(word=w,meaning=m,topic_id=tm[n].id)); added+=1
  db.commit(); print(f"{len(TOPICS)} topics ensured; {added} new words added; {linked} existing words categorized.")
 except Exception: db.rollback(); raise
 finally: db.close()
if __name__=="__main__": main()
