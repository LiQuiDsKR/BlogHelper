"""
Flask 웹 서버 - 댓글 표시 및 AI 답글 추천
"""

from flask import Flask, render_template, jsonify, request
import json
import os
import re
from dotenv import load_dotenv
import sys
from datetime import datetime, date
from urllib.request import Request, urlopen
from urllib.parse import urljoin, urlparse, urlunparse
from urllib.error import HTTPError, URLError

try:
    import google.generativeai as genai
except Exception:
    genai = None

# crawler 모듈 import
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from crawler import NaverBlogCommentCrawler

load_dotenv()

app = Flask(__name__)

GEMINI_MODEL = os.getenv('GEMINI_MODEL', 'gemini-2.5-flash')
GEMINI_API_KEY = os.getenv('GEMINI_API_KEY')
GEMINI_USAGE_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'gemini_usage.json')
GEMINI_DAILY_LIMIT = int(os.getenv('GEMINI_DAILY_LIMIT', '20'))

gemini_model = None
if genai and GEMINI_API_KEY:
    genai.configure(api_key=GEMINI_API_KEY)
    gemini_model = genai.GenerativeModel(GEMINI_MODEL)
else:
    print("[!] GEMINI_API_KEY를 찾을 수 없습니다.")
    print("[*] .env 파일에 GEMINI_API_KEY를 설정해주세요.")


def get_today_iso():
    return date.today().isoformat()


def load_gemini_usage():
    """오늘 Gemini 사용량 로드"""
    default_data = {
        'date': get_today_iso(),
        'attempts': 0,
        'successes': 0,
        'failures': 0,
        'last_used_at': None,
        'last_error': None,
        'last_status': None,
        'model': GEMINI_MODEL,
    }

    try:
        with open(GEMINI_USAGE_FILE, 'r', encoding='utf-8') as f:
            data = json.load(f)
    except FileNotFoundError:
        return default_data
    except Exception:
        return default_data

    if data.get('date') != get_today_iso():
        return default_data

    data.setdefault('attempts', 0)
    data.setdefault('successes', 0)
    data.setdefault('failures', 0)
    data.setdefault('last_used_at', None)
    data.setdefault('last_error', None)
    data.setdefault('last_status', None)
    data['model'] = GEMINI_MODEL
    return data


def save_gemini_usage(data):
    """Gemini 사용량 저장"""
    payload = dict(data)
    payload['date'] = get_today_iso()
    payload['model'] = GEMINI_MODEL

    with open(GEMINI_USAGE_FILE, 'w', encoding='utf-8') as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)


def call_gemini_generate(prompt):
    """Gemini API 호출"""
    if not gemini_model:
        raise RuntimeError('Gemini가 설정되지 않았습니다.')

    usage = load_gemini_usage()
    usage['attempts'] = int(usage.get('attempts', 0)) + 1
    usage['last_used_at'] = datetime.now().isoformat(timespec='seconds')
    usage['last_status'] = '진행중'
    save_gemini_usage(usage)

    try:
        response = gemini_model.generate_content(prompt)
        text = (response.text or '').strip()
        if not text:
            raise RuntimeError('Gemini 응답이 비어 있습니다.')

        usage = load_gemini_usage()
        usage['successes'] = int(usage.get('successes', 0)) + 1
        usage['last_used_at'] = datetime.now().isoformat(timespec='seconds')
        usage['last_error'] = None
        usage['last_status'] = '200'
        save_gemini_usage(usage)
        return text
    except Exception as e:
        usage = load_gemini_usage()
        usage['failures'] = int(usage.get('failures', 0)) + 1
        usage['last_used_at'] = datetime.now().isoformat(timespec='seconds')
        usage['last_error'] = str(e)
        lowered = str(e).lower()
        if '429' in lowered or 'quota' in lowered or 'rate limit' in lowered:
            usage['last_status'] = '429'
        else:
            usage['last_status'] = '실패'
        save_gemini_usage(usage)
        raise


def is_hidden_comment(comment):
    """비밀 댓글(Unknown/No content) 판별"""
    writer = (comment.get('writer') or '').strip()
    content = (comment.get('content') or '').strip()
    if writer == 'Unknown':
        return True
    if content in {'', 'No content'}:
        return True
    return False


def filter_hidden_comments(comments):
    """비밀 댓글과 비밀 대댓글을 제거"""
    visible_comments = []
    for comment in comments or []:
        if is_hidden_comment(comment):
            continue

        sanitized = dict(comment)
        replies = sanitized.get('replies', [])
        sanitized['replies'] = [reply for reply in replies if not is_hidden_comment(reply)]
        visible_comments.append(sanitized)

    return visible_comments


def load_target_data():
    """target_comments.json 전체 데이터 로드"""
    try:
        with open('target_comments.json', 'r', encoding='utf-8') as f:
            data = json.load(f)
            comments = filter_hidden_comments(data.get('comments', []))
            data['comments'] = comments
            metadata = data.get('metadata', {})
            metadata['need_reply'] = len(comments)
            data['metadata'] = metadata
            return data
    except FileNotFoundError:
        return {'metadata': {}, 'comments': []}


def load_comments():
    """답글 대상 댓글 목록 로드"""
    data = load_target_data()
    return data.get('comments', [])


def normalize_blog_url(raw_url):
    """m.blog.naver.com 링크를 blog.naver.com으로 정규화"""
    url = (raw_url or '').strip()
    if not url:
        return ''

    if not url.startswith('http'):
        url = f"https://blog.naver.com/{url.lstrip('/')}"

    parsed = urlparse(url)
    host = parsed.netloc.lower()

    if host == 'm.blog.naver.com':
        parsed = parsed._replace(netloc='blog.naver.com')

    return urlunparse(parsed)


def format_model_error(error):
    """AI 오류를 사용자 친화 메시지로 변환"""
    message = str(error)
    lowered = message.lower()

    if '429' in lowered or 'quota' in lowered or 'rate limit' in lowered:
        return 'API 사용량 한도를 초과했습니다. 잠시 후 다시 시도해주세요. 무료 티어는 일일 요청 제한이 있습니다.'
    if 'gemini' in lowered and ('api key' in lowered or 'not configured' in lowered):
        return 'Gemini API 키가 설정되지 않았습니다. .env 파일을 확인해주세요.'

    return f'AI 생성 중 오류가 발생했습니다: {message}'


def build_post_context_text(post_title='', post_summary=''):
    """포스트 컨텍스트 텍스트 구성"""
    parts = []
    if post_title:
        parts.append(f"포스트 제목: {post_title}")
    if post_summary:
        parts.append(f"포스트 본문 요약: {post_summary}")
    return '\n'.join(parts)


def normalize_text(text):
    """공백 정리"""
    return re.sub(r'\s+', ' ', text or '').strip()


def split_sentences(text):
    """문장 분리"""
    normalized = normalize_text(text)
    if not normalized:
        return []
    parts = re.split(r'(?<=[.!?])\s+|\n+', normalized)
    return [normalize_text(p) for p in parts if len(normalize_text(p)) >= 10]


def extract_keywords(text, top_n=8):
    """단순 빈도 기반 키워드 추출"""
    stopwords = {
        '그리고', '하지만', '그래서', '정말', '진짜', '오늘', '이번', '그냥', '이런',
        '저런', '같은', '있는', '없는', '입니다', '있습니다', '합니다', '했어요',
        '있어요', '네요', '후기', '포스팅', '사진', '메뉴', '가격', '내용', '본문'
    }

    words = re.findall(r'[가-힣A-Za-z0-9]{2,}', text or '')
    counter = {}
    for word in words:
        if word in stopwords:
            continue
        counter[word] = counter.get(word, 0) + 1

    sorted_words = sorted(counter.items(), key=lambda x: x[1], reverse=True)
    return [word for word, _ in sorted_words[:top_n]]


def summarize_post_content(title, content):
    """AI 없이 규칙 기반 본문 요약"""
    full_text = normalize_text(content)
    if not full_text:
        return ''

    sentences = split_sentences(full_text)
    if not sentences:
        return full_text[:450]

    keywords = extract_keywords(f"{title} {full_text}")
    selected = []

    for sentence in sentences:
        if len(selected) >= 4:
            break

        score = sum(1 for keyword in keywords[:5] if keyword in sentence)
        if score == 0 and len(sentence) < 25:
            continue
        if any(noisy in sentence for noisy in ['공감', '댓글', '이웃', '좋아요', '광고']):
            continue

        selected.append((score, sentence))

    if not selected:
        selected = [(0, sentence) for sentence in sentences[:4]]

    selected.sort(key=lambda x: x[0], reverse=True)
    summary = ' '.join(sentence for _, sentence in selected[:3])
    return summary[:450].strip()


def extract_post_title_and_content(html):
    """포스트 HTML에서 제목/본문 정적 추출"""
    from bs4 import BeautifulSoup

    soup = BeautifulSoup(html, 'html.parser')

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
    content = ''

    for selector in title_selectors:
        node = soup.select_one(selector)
        if node:
            title = normalize_text(node.get_text(' ', strip=True))
            if title:
                break

    for selector in content_selectors:
        node = soup.select_one(selector)
        if node:
            content = normalize_text(node.get_text(' ', strip=True))
            if content:
                break

    return title, content


def fetch_post_context_from_url(blog_url):
    """메인 페이지에서 iframe src를 찾아 포스트 제목/본문 추출"""
    from bs4 import BeautifulSoup

    blog_url = normalize_blog_url(blog_url)

    headers = {
        'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36'
    }

    main_request = Request(blog_url, headers=headers)
    with urlopen(main_request, timeout=15) as response:
        main_html = response.read().decode('utf-8', errors='ignore')

    main_soup = BeautifulSoup(main_html, 'html.parser')
    iframe = main_soup.find('iframe', id='mainFrame')
    if not iframe or not iframe.get('src'):
        raise ValueError('mainFrame iframe을 찾지 못했습니다.')

    iframe_url = urljoin('https://blog.naver.com', iframe.get('src'))

    post_request = Request(iframe_url, headers=headers)
    with urlopen(post_request, timeout=15) as response:
        post_html = response.read().decode('utf-8', errors='ignore')

    post_title, post_content = extract_post_title_and_content(post_html)
    post_summary = summarize_post_content(post_title, post_content)

    return {
        'url': blog_url,
        'iframe_url': iframe_url,
        'post_title': post_title,
        'post_content': post_content,
        'post_summary': post_summary,
        'content_length': len(post_content)
    }


def parse_generated_comments(response_text):
    """[댓글 n] 포맷 파싱"""
    comments = []
    lines = response_text.split('\n')
    current = []

    for line in lines:
        if line.strip().startswith('[댓글'):
            if current:
                comments.append('\n'.join(current).strip())
                current = []
            continue

        if line.strip():
            current.append(line.strip())

    if current:
        comments.append('\n'.join(current).strip())

    return [comment for comment in comments if comment]


def generate_post_comments(post_title, post_content, count=5):
    """제목/본문 전체 기반 댓글 생성"""
    prompt = f"""당신은 네이버 블로그 이웃입니다. 아래 포스트를 읽고 자연스러운 댓글 {count}개를 작성해주세요.
댓글은 서로 다른 관점으로 작성하고, 각 댓글은 1~2문장으로 작성합니다.
과장된 칭찬만 반복하지 말고, 본문 핵심 포인트를 반영해주세요.
말투는 친근한 구어체로 작성하고, 문장부호 . , 사용은 최소화합니다.
이모지는 댓글당 최대 1개까지만 허용합니다.

포스트 제목: {post_title}
포스트 본문 전체:
{post_content}

반드시 다음 형식으로 출력해주세요:
[댓글 1]
댓글 내용

[댓글 2]
댓글 내용
"""

    try:
        text = call_gemini_generate(prompt)
        parsed = parse_generated_comments(text)
        if not parsed:
            raise RuntimeError('댓글 생성 결과가 비어 있습니다.')
        return parsed[:count]
    except Exception as e:
        raise RuntimeError(format_model_error(e))


def generate_reply(comment_content, commenter_name, post_title='', post_summary=''):
    """
    Gemini를 사용하여 답글 생성 (단일 댓글)
    
    Args:
        comment_content: 원댓글 내용
        commenter_name: 댓글 작성자 이름
    
    Returns:
        생성된 답글 텍스트
    """
    post_context = build_post_context_text(post_title, post_summary)

    prompt = f"""당신은 네이버 블로그 주인입니다. 아래 댓글에 대한 친근하고 정중한 답글을 작성해주세요.
답글은 기본 1~2문장으로 정하되 상대방의 댓글의 길이에 비례합니다.
정성들여 쓴 댓글에는 비슷한 분량의 정성들인 댓글을 작성해야합니다.
블로그 운영자 톤으로 작성하며, 감정 표현(이모지 등)을 자연스럽게 포함해주세요.
이모지는 문장당 0~1개 정도로, 댓글에 2개의 이모지를 초과하지 않도록 합니다.
상대방을 부르는 목적으로 댓글 작성자 이름을 부르며 댓글을 시작하지는 마세요.
다만 권유 등으로 상대방의 이름을 언급해야 하는 상황에서는 댓글 작성자 이름을 사용하세요.
댓글 내용에 온점과 쉼표 (. ,)는 되도록 사용하지 않습니다.
댓글은 구어체이므로, 약간의 맞춤법 오타를 허용합니다.
특히 '했', '었' 과 같이 쌍시옷 받침을 '햇', '엇'과 같이 단일 시옷 받침으로 사용하는것을 권장합니다.
댓글의 끝은 다음 중 하나로 마무리합니다 : 'ㅎㅎ', '!', '!!', ~, (이모지)

{post_context}

댓글 작성자: {commenter_name}
댓글 내용: {comment_content}

답글:"""
    
    try:
        return call_gemini_generate(prompt)
    except Exception as e:
        return f"⚠️ {format_model_error(e)}"


def generate_all_replies(comments, post_title='', post_summary=''):
    """
    모든 댓글에 대한 답글을 일괄 생성
    
    Args:
        comments: 댓글 리스트
    
    Returns:
        댓글별 생성된 답글 딕셔너리 {index: reply_text}
    """
    # 모든 댓글을 하나의 프롬프트로 처리
    comments_text = ""
    for idx, comment in enumerate(comments):
        comments_text += f"""
[댓글 {idx + 1}]
작성자: {comment.get('writer', 'Unknown')}
내용: {comment.get('content', '')}
---"""
    
    post_context = build_post_context_text(post_title, post_summary)

    prompt = f"""당신은 네이버 블로그 주인입니다. 아래 댓글들에 대한 친근하고 정중한 답글들을 작성해주세요.
각 답글은 기본 1~2문장으로 정하되 상대방의 댓글의 길이에 비례합니다.
정성들여 쓴 댓글에는 비슷한 분량의 정성들인 댓글을 작성해야합니다.
블로그 운영자 톤으로 작성하며, 감정 표현(이모지 등)을 자연스럽게 포함해주세요.
이모지는 문장당 0~1개 정도로, 댓글에 2개의 이모지를 초과하지 않도록 합니다.
댓글 작성자 이름을 꼭 포함할 필요는 없습니다.
다만 권유 등으로 상대방의 이름을 언급해야 하는 상황에서는 댓글 작성자 이름을 사용하세요.
댓글 내용에 온점과 쉼표 (. ,)는 되도록 사용하지 않습니다.
댓글은 구어체이므로, 약간의 맞춤법 오타를 허용합니다.
특히 '했', '었' 과 같이 쌍시옷 받침을 '햇', '엇'과 같이 단일 시옷 받침으로 사용하는것을 권장합니다.
각 댓글의 끝은 다음 중 하나로 마무리합니다 : 'ㅎㅎ', '!', '!!', ~, (이모지)

{post_context}

다음 형식으로 답글들을 작성해주세요:
[답글 1]
답글 내용

[답글 2]
답글 내용

... (이런 식으로 계속)

댓글들:
{comments_text}

답글들:"""
    
    try:
        response_text = call_gemini_generate(prompt)
        
        # 응답 파싱: [답글 1], [답글 2], ... 형식으로 분리
        replies = {}
        lines = response_text.split('\n')
        current_idx = -1
        current_reply = []
        
        for line in lines:
            if line.startswith('[답글'):
                # 이전 답글 저장
                if current_idx >= 0:
                    replies[current_idx] = '\n'.join(current_reply).strip()
                
                # 새 답글 시작
                try:
                    current_idx = int(line.split('[답글')[1].split(']')[0].strip()) - 1
                    current_reply = []
                except:
                    pass
            else:
                if current_idx >= 0 and line.strip():
                    current_reply.append(line)
        
        # 마지막 답글 저장
        if current_idx >= 0:
            replies[current_idx] = '\n'.join(current_reply).strip()
        
        return replies
        
    except Exception as e:
        raise RuntimeError(format_model_error(e))


def call_gemini_generate(prompt):
    """Gemini API 호출 및 사용량 기록"""
    if not gemini_model:
        raise RuntimeError('Gemini가 설정되지 않았습니다.')

    usage = load_gemini_usage()
    usage['attempts'] = int(usage.get('attempts', 0)) + 1
    usage['last_used_at'] = datetime.now().isoformat(timespec='seconds')
    save_gemini_usage(usage)

    try:
        response = gemini_model.generate_content(prompt)
        text = (response.text or '').strip()
        if not text:
            raise RuntimeError('Gemini 응답이 비어 있습니다.')

        usage = load_gemini_usage()
        usage['successes'] = int(usage.get('successes', 0)) + 1
        usage['last_used_at'] = datetime.now().isoformat(timespec='seconds')
        usage['last_error'] = None
        save_gemini_usage(usage)
        return text
    except Exception as e:
        usage = load_gemini_usage()
        usage['failures'] = int(usage.get('failures', 0)) + 1
        usage['last_used_at'] = datetime.now().isoformat(timespec='seconds')
        usage['last_error'] = str(e)
        save_gemini_usage(usage)
        raise


@app.route('/')
def index():
    """메뉴 홈"""
    return render_template('index.html', active_page='home')


@app.route('/feature/reply-comments')
def feature_reply_comments():
    """기능 1: 댓글 기반 대댓글 추천"""
    return render_template('reply_comments.html', active_page='reply-comments')


@app.route('/feature/post-comment')
def feature_post_comment():
    """기능 2: 제목/본문 기반 댓글 추천"""
    return render_template('post_comment.html', active_page='post-comment')


@app.route('/api/comments')
def api_comments():
    """댓글 API"""
    target_data = load_target_data()
    comments = target_data.get('comments', [])
    return jsonify({
        'success': True,
        'count': len(comments),
        'comments': comments,
        'metadata': target_data.get('metadata', {})
    })


@app.route('/api/gemini-usage')
def api_gemini_usage():
    """오늘 Gemini 사용량 조회"""
    usage = load_gemini_usage()
    attempts = int(usage.get('attempts', 0))
    successes = int(usage.get('successes', 0))
    failures = int(usage.get('failures', 0))
    remaining = max(GEMINI_DAILY_LIMIT - attempts, 0)

    return jsonify({
        'success': True,
        'usage': {
            'date': usage.get('date'),
            'model': usage.get('model', GEMINI_MODEL),
            'attempts': attempts,
            'successes': successes,
            'failures': failures,
            'remaining': remaining,
            'daily_limit': GEMINI_DAILY_LIMIT,
            'last_used_at': usage.get('last_used_at'),
            'last_status': usage.get('last_status') or ('200' if successes > 0 and failures == 0 else '실패' if failures > 0 else None),
        }
    })


@app.route('/api/fetch-post-content', methods=['POST'])
def api_fetch_post_content():
    """URL 기반 정적 포스트 본문 추출"""
    data = request.get_json() or {}
    blog_url = (data.get('url') or '').strip()

    if not blog_url:
        return jsonify({'success': False, 'error': 'URL이 필요합니다.'}), 400

    try:
        context = fetch_post_context_from_url(blog_url)
        if not context.get('post_title') and not context.get('post_content'):
            return jsonify({'success': False, 'error': '제목/본문을 추출하지 못했습니다.'}), 400

        return jsonify({'success': True, 'context': context})
    except Exception as e:
        return jsonify({'success': False, 'error': f'포스트 추출 실패: {str(e)}'}), 500


@app.route('/api/generate-post-comments', methods=['POST'])
def api_generate_post_comments():
    """제목/본문 기반 댓글 생성"""
    data = request.get_json() or {}
    post_title = (data.get('post_title') or '').strip()
    post_content = (data.get('post_content') or '').strip()
    count = data.get('count', 5)

    if not post_title and not post_content:
        return jsonify({'success': False, 'error': '제목 또는 본문 내용이 필요합니다.'}), 400

    try:
        count = int(count)
    except Exception:
        count = 5
    count = max(1, min(count, 10))

    try:
        comments = generate_post_comments(post_title, post_content, count)
        if not comments:
            return jsonify({'success': False, 'error': '댓글 생성에 실패했습니다.'}), 500

        return jsonify({'success': True, 'comments': comments})
    except Exception as e:
        return jsonify({'success': False, 'error': str(e)}), 500


@app.route('/api/crawl', methods=['POST'])
def api_crawl():
    """블로그 URL에서 댓글 크롤링"""
    data = request.get_json()
    blog_url = data.get('url', '').strip()
    
    if not blog_url:
        return jsonify({
            'success': False,
            'error': 'URL이 필요합니다.'
        }), 400
    
    blog_url = normalize_blog_url(blog_url)
    
    try:
        print(f"\n[*] 크롤링 시작: {blog_url}")
        
        # 크롤러 실행
        crawler = NaverBlogCommentCrawler(blog_url)
        crawler.start_driver()
        crawler.navigate_to_iframe()
        crawler.extract_post_context()
        
        # 댓글 버튼 찾기 및 클릭
        button = crawler.find_comment_button()
        if not button:
            if crawler.driver:
                crawler.driver.quit()
            return jsonify({
                'success': False,
                'error': '댓글 버튼을 찾을 수 없습니다.'
            }), 400
        
        crawler.scroll_to_element(button)
        crawler.click_comment_button(button)
        crawler.wait_for_comments_to_load()
        
        # 댓글 추출
        if not crawler.extract_comments():
            return jsonify({
                'success': False,
                'error': '댓글을 추출할 수 없습니다.'
            }), 400
        
        # 파일로 저장
        crawler.save_comments()
        target_comments = crawler.get_comments_without_blog_owner_reply()
        
        # target_comments.json 저장
        target_data = {
            'metadata': {
                'total_comments': len(crawler.comments),
                'need_reply': len(target_comments),
                'url': blog_url,
                'post_title': crawler.post_title,
                'post_summary': crawler.post_summary
            },
            'comments': target_comments
        }
        
        with open('target_comments.json', 'w', encoding='utf-8') as f:
            json.dump(target_data, f, ensure_ascii=False, indent=2)
        
        # 드라이버 종료
        crawler.driver.quit()
        
        print(f"[+] 크롤링 완료: {len(crawler.comments)}개 댓글, {len(target_comments)}개 답글 필요")
        
        return jsonify({
            'success': True,
            'total_comments': len(crawler.comments),
            'need_reply': len(target_comments),
            'message': f'{len(crawler.comments)}개의 댓글을 수집했습니다. {len(target_comments)}개의 댓글이 답글을 기다리고 있습니다.'
        })
        
    except Exception as e:
        print(f"[!] 크롤링 오류: {str(e)}")
        return jsonify({
            'success': False,
            'error': f'크롤링 실패: {str(e)}'
        }), 500


@app.route('/api/generate-reply', methods=['POST'])
def api_generate_reply():
    """답글 생성 API (단일 댓글)"""
    data = request.get_json()
    comment_content = data.get('content', '')
    commenter_name = data.get('writer', 'Unknown')
    post_title = data.get('post_title', '')
    post_summary = data.get('post_summary', '')

    if not post_title and not post_summary:
        target_data = load_target_data()
        metadata = target_data.get('metadata', {})
        post_title = metadata.get('post_title', '')
        post_summary = metadata.get('post_summary', '')
    
    if not comment_content:
        return jsonify({
            'success': False,
            'error': '댓글 내용이 없습니다.'
        }), 400

    if is_hidden_comment({'writer': commenter_name, 'content': comment_content}):
        return jsonify({
            'success': False,
            'error': '비밀 댓글은 답글 추천 대상이 아닙니다.'
        }), 400
    
    reply = generate_reply(comment_content, commenter_name, post_title, post_summary)
    
    return jsonify({
        'success': True,
        'reply': reply
    })


@app.route('/api/generate-all-replies', methods=['POST'])
def api_generate_all_replies():
    """모든 댓글 일괄 생성 API"""
    data = request.get_json()
    comments = data.get('comments', [])
    post_title = data.get('post_title', '')
    post_summary = data.get('post_summary', '')

    if not post_title and not post_summary:
        target_data = load_target_data()
        metadata = target_data.get('metadata', {})
        post_title = metadata.get('post_title', '')
        post_summary = metadata.get('post_summary', '')
    
    comments = filter_hidden_comments(comments)

    if not comments:
        return jsonify({
            'success': False,
            'error': '댓글이 없습니다.'
        }), 400
    
    try:
        replies = generate_all_replies(comments, post_title, post_summary)
        if not replies:
            return jsonify({
                'success': False,
                'error': '답글 생성 결과가 비어 있습니다. 잠시 후 다시 시도해주세요.'
            }), 500

        return jsonify({
            'success': True,
            'replies': replies
        })
    except Exception as e:
        return jsonify({
            'success': False,
            'error': format_model_error(e)
        }), 500


if __name__ == '__main__':
    print("\n" + "="*70)
    print("네이버 블로그 댓글 AI 추천 시스템")
    print("="*70)
    print(f"[*] GEMINI_MODEL: {GEMINI_MODEL} / key={'설정됨' if GEMINI_API_KEY else '미설정'}")
    usage = load_gemini_usage()
    print(f"[*] 오늘 Gemini 사용량: {usage.get('attempts', 0)}/{GEMINI_DAILY_LIMIT}")
    print("\n[*] Flask 서버 시작...")
    print("[+] http://localhost:5000 에서 접속 가능합니다")
    print("\n[!] Ctrl+C로 종료\n")
    
    app.run(debug=True, port=5000)
