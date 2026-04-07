"""
네이버 블로그 댓글 크롤러
댓글 버튼까지 스크롤 → 클릭 → 댓글 렌더링 대기 → 추출
"""

from selenium import webdriver
from selenium.webdriver.common.by import By
from selenium.webdriver.common.action_chains import ActionChains
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from bs4 import BeautifulSoup
import time
import json
import sys
import re


class NaverBlogCommentCrawler:
    def __init__(self, blog_url):
        self.blog_url = blog_url
        self.driver = None
        self.comments = []
        self.post_title = ""
        self.post_summary = ""

    def _normalize_text(self, text):
        """공백 정리"""
        return re.sub(r'\s+', ' ', text or '').strip()

    def _is_secret_comment(self, writer, content):
        """비밀 댓글/비정상 댓글 여부 판별"""
        normalized_writer = self._normalize_text(writer)
        normalized_content = self._normalize_text(content)
        if normalized_writer == "Unknown":
            return True
        if normalized_content in {"", "No content"}:
            return True
        return False

    def _split_sentences(self, text):
        """문장 단위로 분리"""
        normalized = self._normalize_text(text)
        if not normalized:
            return []

        parts = re.split(r'(?<=[.!?])\s+|\n+', normalized)
        sentences = []
        for part in parts:
            sentence = self._normalize_text(part)
            if len(sentence) >= 10:
                sentences.append(sentence)
        return sentences

    def _extract_keywords(self, text, top_n=8):
        """단순 빈도 기반 키워드 추출"""
        stopwords = {
            '그리고', '하지만', '그래서', '정말', '진짜', '오늘', '이번', '그냥', '이런',
            '저런', '같은', '있는', '없는', '입니다', '있습니다', '합니다', '했어요',
            '있어요', '네요', '후기', '포스팅', '사진', '메뉴', '가격'
        }
        words = re.findall(r'[가-힣A-Za-z0-9]{2,}', text or '')
        counter = {}
        for word in words:
            if word in stopwords:
                continue
            counter[word] = counter.get(word, 0) + 1

        sorted_words = sorted(counter.items(), key=lambda x: x[1], reverse=True)
        return [word for word, _ in sorted_words[:top_n]]

    def summarize_post_content(self, title, content):
        """AI 없이 규칙 기반으로 본문 요약 생성"""
        full_text = self._normalize_text(content)
        if not full_text:
            return ""

        sentences = self._split_sentences(full_text)
        if not sentences:
            return full_text[:350]

        keywords = self._extract_keywords(f"{title} {full_text}")
        selected = []

        # 제목과 연관된 키워드가 포함된 문장을 우선 선택
        for sentence in sentences:
            if len(selected) >= 4:
                break

            score = 0
            for keyword in keywords[:5]:
                if keyword in sentence:
                    score += 1

            # 너무 짧거나 형식적인 문장은 제외
            if score == 0 and len(sentence) < 25:
                continue
            if any(noisy in sentence for noisy in ['공감', '댓글', '이웃', '좋아요', '광고']):
                continue

            selected.append((score, sentence))

        if not selected:
            selected = [(0, sentence) for sentence in sentences[:4]]

        selected.sort(key=lambda x: x[0], reverse=True)
        ordered = [sentence for _, sentence in selected[:3]]
        summary = ' '.join(ordered)

        # 프롬프트 길이 제어
        return summary[:450].strip()

    def extract_post_context(self):
        """페이지 HTML 구조를 분석해 제목/본문을 정적으로 추출"""
        try:
            soup = BeautifulSoup(self.driver.page_source, 'html.parser')

            title_selectors = [
                'div.se-title-text span',
                'h3.se_textarea',
                'span.pcol1.itemSubjectBoldfont',
                'title'
            ]

            content_selectors = [
                'div.se-main-container',
                'div#postViewArea',
                'div.post_ct'
            ]

            title = ''
            for selector in title_selectors:
                node = soup.select_one(selector)
                if node:
                    title = self._normalize_text(node.get_text(' ', strip=True))
                    if title:
                        break

            content = ''
            for selector in content_selectors:
                node = soup.select_one(selector)
                if node:
                    content = self._normalize_text(node.get_text(' ', strip=True))
                    if content:
                        break

            self.post_title = title
            self.post_summary = self.summarize_post_content(title, content)

            print(f"[+] 포스트 제목 추출: {self.post_title[:60] if self.post_title else '없음'}")
            print(f"[+] 포스트 요약 생성: {len(self.post_summary)}자")
            return True

        except Exception as e:
            print(f"[!] 포스트 컨텍스트 추출 오류: {e}")
            return False
        
    def start_driver(self):
        """Chrome 드라이버 시작"""
        options = webdriver.ChromeOptions()
        options.add_argument('--no-sandbox')
        options.add_argument('--disable-dev-shm-usage')
        options.add_argument('user-agent=Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36')
        
        self.driver = webdriver.Chrome(options=options)
        print("[+] Chrome 드라이버 시작")
        
    def navigate_to_iframe(self):
        """메인 페이지에서 iframe URL 추출 후 실제 포스트로 이동"""
        print("\n[*] 메인 페이지 로드 중...")
        self.driver.get(self.blog_url)
        time.sleep(2)
        
        try:
            iframe = self.driver.find_element(By.ID, 'mainFrame')
            iframe_src = iframe.get_attribute('src')
            
            if not iframe_src.startswith('http'):
                iframe_src = f"https://blog.naver.com{iframe_src}"
            
            print(f"[+] iframe 감지")
            print(f"[+] 포스트 페이지로 이동...")
            
            self.driver.get(iframe_src)
            time.sleep(3)
            
            print(f"[+] 현재 URL: {self.driver.current_url[:80]}...")
            
        except Exception as e:
            print(f"[!] iframe 처리 중 오류: {e}")
            
    def find_comment_button(self):
        """댓글 버튼 찾기"""
        print("\n[*] 댓글 버튼 검색 중...")
        
        button_selectors = [
            "a#btn_comment_2",
            "a.btn_comment",
            "button[class*='comment']",
            "a[class*='_floating_bottom_btn_comment']",
        ]
        
        for selector in button_selectors:
            try:
                button = self.driver.find_element(By.CSS_SELECTOR, selector)
                if button.is_displayed():
                    print(f"[+] 댓글 버튼 발견: {selector}")
                    return button
            except:
                pass
        
        print("[-] 댓글 버튼을 찾을 수 없음")
        return None
    
    def scroll_to_element(self, element):
        """특정 요소까지 스크롤"""
        try:
            # 요소가 화면에 보이도록 천천히 스크롤
            self.driver.execute_script(
                "arguments[0].scrollIntoView({behavior: 'smooth', block: 'center'});",
                element
            )
            time.sleep(2)  # 스크롤 완료 대기
            print("[+] 댓글 버튼 위치로 스크롤 완료")
            return True
        except Exception as e:
            print(f"[!] 스크롤 오류: {e}")
            return False
    
    def click_comment_button(self, button):
        """댓글 버튼 클릭"""
        try:
            print("\n[*] 댓글 버튼 클릭 중...")
            
            # 마우스로 클릭 시도
            actions = ActionChains(self.driver)
            actions.move_to_element(button).click().perform()
            
            time.sleep(2)
            print("[+] 댓글 버튼 클릭 완료")
            return True
            
        except Exception as e:
            print(f"[!] 클릭 오류: {e}")
            try:
                # JavaScript로 클릭 시도
                self.driver.execute_script("arguments[0].click();", button)
                time.sleep(2)
                print("[+] JavaScript로 댓글 버튼 클릭")
                return True
            except:
                return False
    
    def wait_for_comments_to_load(self, max_wait=15):
        """댓글이 로드될 때까지 대기"""
        print(f"\n[*] 댓글 렌더링 대기 중... (최대 {max_wait}초)")
        
        start_time = time.time()
        last_html_size = 0
        stable_count = 0
        
        while time.time() - start_time < max_wait:
            try:
                # naverComment 컨테이너의 HTML 크기 확인
                comment_containers = self.driver.find_elements(
                    By.CSS_SELECTOR, 
                    "div[id^='naverComment_']"
                )
                
                if comment_containers:
                    current_html = self.driver.page_source
                    current_size = len(current_html)
                    
                    elapsed = int(time.time() - start_time)
                    
                    if current_size > last_html_size:
                        print(f"[*] {elapsed}초: 댓글 데이터 로드 중... ({current_size} bytes)")
                        stable_count = 0
                    else:
                        stable_count += 1
                        print(f"[*] {elapsed}초: 안정 상태 ({stable_count}/3)")
                    
                    last_html_size = current_size
                    
                    # 3회 연속 크기 변화 없으면 로드 완료
                    if stable_count >= 3:
                        print("[+] 댓글 로드 완료")
                        return True
                
                time.sleep(1)
                
            except Exception as e:
                print(f"[!] 대기 중 오류: {e}")
                time.sleep(1)
        
        print(f"[!] {max_wait}초 초과")
        return False
    
    def extract_comments(self):
        """페이지에서 댓글 추출 (계층 구조 포함)"""
        print("\n[*] 댓글 추출 중...")
        
        try:
            page_source = self.driver.page_source
            soup = BeautifulSoup(page_source, 'html.parser')
            
            # 댓글 항목 찾기 (원댓글만)
            main_comments = soup.find_all('li', {'class': lambda x: x and 'u_cbox_comment' in x})
            
            print(f"[+] {len(main_comments)}개의 댓글 발견")
            
            if not main_comments:
                print("[-] 댓글을 찾을 수 없음")
                return False
            
            # 각 댓글 파싱
            for idx, item in enumerate(main_comments):
                try:
                    comment_data = {}
                    
                    # 닉네임
                    nick_elem = item.select_one('span.u_cbox_nick')
                    writer = nick_elem.get_text(strip=True) if nick_elem else "Unknown"
                    comment_data['writer'] = writer
                    
                    # 내용
                    content_elem = item.select_one('span.u_cbox_contents')
                    content = content_elem.get_text(strip=True) if content_elem else "No content"
                    comment_data['content'] = content

                    # 비밀 댓글(Unknown/No content)은 노출/추천 대상에서 제외
                    if self._is_secret_comment(writer, content):
                        print(f"  [SKIP] 비밀 댓글 제외: writer={writer}, content={content[:20]}")
                        continue
                    
                    # 시간
                    date_elem = item.select_one('span.u_cbox_date')
                    date = date_elem.get_text(strip=True) if date_elem else "Unknown"
                    comment_data['date'] = date
                    
                    # 블로그 주인 여부 - data-info 속성에서 확인
                    data_info = item.get('data-info', '')
                    is_manager = 'manager:true' in data_info
                    comment_data['is_blog_owner'] = is_manager
                    
                    # 대댓글 찾기
                    reply_area = item.find('div', {'class': lambda x: x and 'u_cbox_reply_area' in x})
                    replies = []
                    
                    if reply_area:
                        reply_items = reply_area.find_all('li', {'class': lambda x: x and 'u_cbox_comment' in x})
                        
                        for reply_idx, reply_item in enumerate(reply_items):
                            try:
                                reply_data = {}
                                
                                # 대댓글 작성자
                                reply_nick = reply_item.select_one('span.u_cbox_nick')
                                reply_writer = reply_nick.get_text(strip=True) if reply_nick else "Unknown"
                                reply_data['writer'] = reply_writer
                                
                                # 대댓글 내용
                                reply_content = reply_item.select_one('span.u_cbox_contents')
                                reply_text = reply_content.get_text(strip=True) if reply_content else "No content"
                                reply_data['content'] = reply_text

                                if self._is_secret_comment(reply_writer, reply_text):
                                    continue
                                
                                # 대댓글 시간
                                reply_date = reply_item.select_one('span.u_cbox_date')
                                reply_date_text = reply_date.get_text(strip=True) if reply_date else "Unknown"
                                reply_data['date'] = reply_date_text
                                
                                # 대댓글 작성자가 블로그 주인인지 - data-info 속성에서 확인
                                reply_data_info = reply_item.get('data-info', '')
                                reply_is_manager = 'manager:true' in reply_data_info
                                reply_data['is_blog_owner'] = reply_is_manager
                                
                                replies.append(reply_data)
                                
                            except Exception as e:
                                pass
                    
                    comment_data['replies'] = replies
                    self.comments.append(comment_data)
                    
                    # 출력
                    print(f"  [{idx+1}] {writer} {'(블로그주인)' if is_manager else ''}: {content[:50]}")
                    if replies:
                        print(f"       └ 대댓글 {len(replies)}개")
                    
                except Exception as e:
                    pass
            
            return len(self.comments) > 0
            
        except Exception as e:
            print(f"[-] 추출 오류: {e}")
            return False
    
    def save_comments(self):
        """댓글 저장"""
        with open('comments.json', 'w', encoding='utf-8') as f:
            json.dump(self.comments, f, ensure_ascii=False, indent=2)
        
        print(f"\n[+] {len(self.comments)}개 댓글 저장: comments.json")
    
    def get_comments_without_blog_owner_reply(self):
        """
        블로그 주인이 아직 대댓글을 달지 않은 댓글 찾기
        
        Returns:
            list: 블로그 주인 답글이 없는 댓글들
        """
        target_comments = []
        
        for comment in self.comments:
            if self._is_secret_comment(comment.get('writer', ''), comment.get('content', '')):
                continue

            # 블로그 주인 자신의 댓글은 제외
            if comment.get('is_blog_owner'):
                continue
            
            # 대댓글이 없으면 추가
            if not comment.get('replies'):
                target_comments.append(comment)
                continue
            
            # 대댓글이 있지만 블로그 주인 답글이 없으면 추가
            has_owner_reply = any(reply.get('is_blog_owner') for reply in comment.get('replies', []))
            if not has_owner_reply:
                target_comments.append(comment)
        
        return target_comments
    
    def print_target_comments(self):
        """블로그 주인 답글이 필요한 댓글 출력"""
        target = self.get_comments_without_blog_owner_reply()
        
        if not target:
            print("\n[+] 모든 댓글에 블로그 주인 답글이 있습니다!")
            return
        
        print(f"\n{'='*70}")
        print(f"[자동 답글 필요 댓글: {len(target)}개]")
        print(f"{'='*70}\n")
        
        for idx, comment in enumerate(target, 1):
            print(f"[{idx}] {comment['writer']}")
            print(f"    {comment['content']}")
            print(f"    {comment['date']}")
            
            if comment.get('replies'):
                print(f"    대댓글: {len(comment['replies'])}개 (모두 블로그주인 아님)")
                for reply in comment['replies']:
                    print(f"      - {reply['writer']}: {reply['content'][:40]}")
            else:
                print(f"    대댓글: 없음")
            print()
    
    def save_target_comments(self):
        """블로그 주인 답글이 필요한 댓글을 별도 파일로 저장"""
        target = self.get_comments_without_blog_owner_reply()
        
        output = {
            'metadata': {
                'total_comments': len(self.comments),
                'need_reply': len(target),
                'url': self.blog_url,
                'post_title': self.post_title,
                'post_summary': self.post_summary
            },
            'comments': target
        }
        
        with open('target_comments.json', 'w', encoding='utf-8') as f:
            json.dump(output, f, ensure_ascii=False, indent=2)
        
        print(f"[+] {len(target)}개 댓글 저장: target_comments.json")
    
    def run(self):
        """메인 프로세스"""
        try:
            print("=" * 70)
            print("네이버 블로그 댓글 크롤러")
            print("=" * 70)
            
            self.start_driver()
            self.navigate_to_iframe()
            self.extract_post_context()
            
            # 댓글 버튼 찾기
            button = self.find_comment_button()
            if not button:
                print("\n[!] 댓글 버튼을 찾을 수 없어 수동 처리 모드로 전환")
                print("[*] 페이지를 수동으로 스크롤해주세요...")
                input("    엔터를 누르면 계속합니다...")
                
                # 수동 스크롤 후 대기
                self.wait_for_comments_to_load()
            else:
                # 댓글 버튼까지 스크롤
                if self.scroll_to_element(button):
                    # 댓글 버튼 클릭
                    if self.click_comment_button(button):
                        # 댓글 로드 대기
                        self.wait_for_comments_to_load()
            
            # 댓글 추출
            if self.extract_comments():
                self.save_comments()
                self.print_target_comments()
                self.save_target_comments()
                print(f"\n[✓] 완료!")
            else:
                print(f"\n[!] 댓글을 추출할 수 없었습니다")
            
        except Exception as e:
            print(f"\n[ERROR] {e}")
            import traceback
            traceback.print_exc()
        
        finally:
            if self.driver:
                time.sleep(1)
                self.driver.quit()
                print("[+] 브라우저 종료")


if __name__ == "__main__":
    if len(sys.argv) > 1:
        url = sys.argv[1]
    else:
        url = "https://blog.naver.com/saymydays/224226979476"
    
    crawler = NaverBlogCommentCrawler(url)
    crawler.run()
