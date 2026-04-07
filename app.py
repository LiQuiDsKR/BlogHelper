"""
Flask 웹 서버 - 댓글 표시 및 AI 답글 추천
"""

from flask import Flask, render_template, jsonify, request
import json
import os
from dotenv import load_dotenv
import google.generativeai as genai
import sys

# crawler 모듈 import
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from crawler import NaverBlogCommentCrawler

load_dotenv()

app = Flask(__name__)

# Gemini API 설정
GEMINI_API_KEY = os.getenv('GEMINI_API_KEY')
if GEMINI_API_KEY:
    genai.configure(api_key=GEMINI_API_KEY)
    model = genai.GenerativeModel('gemini-2.5-flash')
else:
    print("[!] GEMINI_API_KEY를 찾을 수 없습니다.")
    print("[*] .env 파일에 GEMINI_API_KEY를 설정해주세요.")
    model = None


def load_comments():
    """target_comments.json 로드"""
    try:
        with open('target_comments.json', 'r', encoding='utf-8') as f:
            data = json.load(f)
            return data.get('comments', [])
    except FileNotFoundError:
        return []


def generate_reply(comment_content, commenter_name):
    """
    Gemini를 사용하여 답글 생성 (단일 댓글)
    
    Args:
        comment_content: 원댓글 내용
        commenter_name: 댓글 작성자 이름
    
    Returns:
        생성된 답글 텍스트
    """
    if not model:
        return "⚠️ API 키가 설정되지 않았습니다."
    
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

댓글 작성자: {commenter_name}
댓글 내용: {comment_content}

답글:"""
    
    try:
        response = model.generate_content(prompt)
        return response.text.strip()
    except Exception as e:
        return f"⚠️ 오류 발생: {str(e)}"


def generate_all_replies(comments):
    """
    모든 댓글에 대한 답글을 일괄 생성
    
    Args:
        comments: 댓글 리스트
    
    Returns:
        댓글별 생성된 답글 딕셔너리 {index: reply_text}
    """
    if not model:
        return {}
    
    # 모든 댓글을 하나의 프롬프트로 처리
    comments_text = ""
    for idx, comment in enumerate(comments):
        comments_text += f"""
[댓글 {idx + 1}]
작성자: {comment.get('writer', 'Unknown')}
내용: {comment.get('content', '')}
---"""
    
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
        response = model.generate_content(prompt)
        response_text = response.text.strip()
        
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
        print(f"[!] 일괄 생성 오류: {str(e)}")
        return {}


@app.route('/')
def index():
    """메인 페이지"""
    return render_template('index.html')


@app.route('/api/comments')
def api_comments():
    """댓글 API"""
    comments = load_comments()
    return jsonify({
        'success': True,
        'count': len(comments),
        'comments': comments
    })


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
    
    if not blog_url.startswith('http'):
        blog_url = f'https://blog.naver.com/{blog_url}'
    
    try:
        print(f"\n[*] 크롤링 시작: {blog_url}")
        
        # 크롤러 실행
        crawler = NaverBlogCommentCrawler(blog_url)
        crawler.start_driver()
        crawler.navigate_to_iframe()
        
        # 댓글 버튼 찾기 및 클릭
        button = crawler.find_comment_button()
        if not button:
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
                'url': blog_url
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
    
    if not comment_content:
        return jsonify({
            'success': False,
            'error': '댓글 내용이 없습니다.'
        }), 400
    
    reply = generate_reply(comment_content, commenter_name)
    
    return jsonify({
        'success': True,
        'reply': reply
    })


@app.route('/api/generate-all-replies', methods=['POST'])
def api_generate_all_replies():
    """모든 댓글 일괄 생성 API"""
    data = request.get_json()
    comments = data.get('comments', [])
    
    if not comments:
        return jsonify({
            'success': False,
            'error': '댓글이 없습니다.'
        }), 400
    
    replies = generate_all_replies(comments)
    
    return jsonify({
        'success': True,
        'replies': replies
    })


if __name__ == '__main__':
    print("\n" + "="*70)
    print("네이버 블로그 댓글 AI 추천 시스템")
    print("="*70)
    print("\n[*] Flask 서버 시작...")
    print("[+] http://localhost:5000 에서 접속 가능합니다")
    print("\n[!] Ctrl+C로 종료\n")
    
    app.run(debug=True, port=5000)
