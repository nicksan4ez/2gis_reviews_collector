import requests
import pandas as pd
import re
import time
import os
import random

API_KEY = '6e7e1929-4ea9-4a5d-8c05-d601860389bd'

HEADERS = {
    'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36',
    'Accept': 'application/json',
    'Referer': 'https://2gis.ru/'
}

OUT_DIR = "out"
MD_DIR = os.path.join(OUT_DIR, "MD")
CSV_DIR = os.path.join(OUT_DIR, "csv")

all_companies_stats = []

def clean_filename(name: str) -> str:
    return re.sub(r'[\\/*?:"<>|]', "", name).strip()

def prepare_directories():
    os.makedirs(MD_DIR, exist_ok=True)
    os.makedirs(CSV_DIR, exist_ok=True)

def safe_float(val):
    """Помогает безопасно сортировать таблицу, даже если рейтинг 'Н/Д'"""
    try:
        return float(val)
    except:
        return 0.0

def save_as_markdown(df, company_name, rating, total_count, distribution, url):
    filename = os.path.join(MD_DIR, f"{clean_filename(company_name)}.md")
    with open(filename, 'w', encoding='utf-8') as f:
        f.write(f"# Отчет: {company_name}\n\n")
        f.write(f"## 📊 Статистика\n")
        f.write(f"- **Рейтинг:** {rating} ⭐\n")
        f.write(f"- **Всего отзывов:** {total_count}\n")
        f.write(f"- **Источник:** [2ГИС]({url})\n\n")
        
        # Выводим распределение оценок (если есть)
        if distribution:
            f.write("### Распределение оценок:\n")
            for s in range(5, 0, -1):
                count = distribution.get(str(s), 0)
                f.write(f"- **{s} ⭐**: {count} шт.\n")
            f.write("\n")
            
        f.write("## 📝 Детальные отзывы\n")
        for _, row in df.iterrows():
            status_tag = " *(Неподтвержденный)*" if not row['Оценен'] else ""
            date_str = str(row['Дата создания'])[:10]
            
            f.write(f"### {row['Имя пользователя']} | {date_str} | {row['Оценка']} ⭐{status_tag}\n")
            f.write(f"{row['Текст отзыва']}\n")
            
            reason = str(row['Причина скрытия'])
            if reason and reason.lower() not in ['nan', 'none', '']:
                f.write(f"\n> ⚠️ *Отзыв скрыт 2ГИС:* {reason}\n")
                
            if row['Ответ представителя']:
                f.write(f"\n> 💬 **Ответ компании:** {row['Ответ представителя']}\n")
            f.write("\n---\n")
    return filename

def create_summary_report():
    if not all_companies_stats:
        return
    filename = os.path.join(MD_DIR, "_Сводный_отчет.md")
    with open(filename, 'w', encoding='utf-8') as f:
        f.write("# 🏆 Сводный аналитический отчет\n\n")
        f.write("| Компания | Рейтинг | Собрано | Всего в 2ГИС | Ссылка |\n")
        f.write("| :--- | :---: | :---: | :---: | :--- |\n")
        
        # Сортировка по реальному рейтингу
        sorted_stats = sorted(all_companies_stats, key=lambda x: safe_float(x.get('rating')), reverse=True)
        
        for s in sorted_stats:
            f.write(f"| {s['name']} | {s['rating']} ⭐ | {s['collected']} | {s['total']} | [Открыть]({s['url']}) |\n")
    print(f"\n📊 Создан сводный отчет: {filename}")

def get_rating_distribution(branch_id):
    """Достает распределение оценок (сколько 5-ок, 4-ок и тд)"""
    api_url = f"https://public-api.reviews.2gis.com/3.0/branches/{branch_id}/reviews/stats"
    try:
        res = requests.get(api_url, params={'key': API_KEY, 'locale': 'ru_RU'}, headers=HEADERS, timeout=10)
        if res.status_code == 200:
            return res.json().get('ratings', {})
    except: pass
    return {}

def fetch_reviews_batch(branch_id, rated_param, offset):
    api_url = f"https://public-api.reviews.2gis.com/3.0/branches/{branch_id}/reviews"
    params = {
        'limit': 50,
        'offset': offset,
        'is_advertiser': 'false',
        'fields': 'meta.providers,meta.branch_rating,meta.branch_reviews_count,meta.total_count,reviews.hiding_reason,reviews.emojis,reviews.trust_factors',
        'without_my_first_review': 'false',
        'rated': rated_param,
        'sort_by': 'friends', 
        'key': API_KEY,
        'locale': 'ru_RU'
    }

    try:
        res = requests.get(api_url, params=params, headers=HEADERS, timeout=15)
        if res.status_code == 200:
            data = res.json()
            return data.get('reviews', []), data.get('meta', {}), None
        else:
            return [], {}, f"HTTP {res.status_code}"
    except Exception as e:
        return [], {}, str(e)

def get_reviews(url):
    match = re.search(r'/firm/(\d+)', url)
    if not match: return
    branch_id = match.group(1)
    
    # Забираем распределение оценок (если 2ГИС его отдает)
    distribution = get_rating_distribution(branch_id)
    
    all_reviews_data = []
    company_name = f"Филиал_{branch_id}"
    
    final_rating = "Н/Д"
    final_total = "Н/Д"

    for rated_status in ['true', 'false']:
        offset = 0
        status_label = "Подтвержденные" if rated_status == 'true' else "Неподтвержденные"
        
        while True:
            reviews, meta, error = fetch_reviews_batch(branch_id, rated_status, offset)
            
            if error:
                print(f"  [!] Ошибка API ({status_label}): {error}")
                break
                
            # Забираем глобальный рейтинг компании из первого успешного ответа
            if meta and final_rating == "Н/Д":
                final_rating = meta.get('branch_rating', "Н/Д")
                final_total = meta.get('branch_reviews_count', "Н/Д")
                
            # Общее кол-во отзывов ИМЕННО в этой категории (подтвержденные или скрытые)
            total_for_this_filter = meta.get('total_count', 0)
                
            if total_for_this_filter == 0 or not reviews:
                break

            for rev in reviews:
                off_ans = rev.get('official_answer') or {}
                if company_name == f"Филиал_{branch_id}" and off_ans.get('org_name'):
                    company_name = off_ans.get('org_name')
                
                rating = rev.get('rating')
                rating_str = str(rating) if rating else "Без оценки"
                
                hiding_reason = rev.get('hiding_reason')
                hiding_reason = hiding_reason if hiding_reason else ""
                
                all_reviews_data.append({
                    'Имя пользователя': rev.get('user', {}).get('name', 'Аноним'),
                    'Оценка': rating_str,
                    'Текст отзыва': str(rev.get('text', '')).replace('\n', ' '),
                    'Ответ представителя': off_ans.get('text', '').replace('\n', ' '),
                    'Причина скрытия': hiding_reason,
                    'Дата создания': rev.get('date_created', ''),
                    'Оценен': rated_status == 'true'
                })
                
            offset += 50
            if offset >= total_for_this_filter: break
            
            print(f"  Сбор ({status_label}): {len(all_reviews_data)} шт...", end='\r')
            time.sleep(random.uniform(1.0, 2.0))

    if all_reviews_data:
        df = pd.DataFrame(all_reviews_data)
        safe_name = clean_filename(company_name)
        
        save_as_markdown(df, safe_name, final_rating, final_total, distribution, url)
        
        csv_filename = os.path.join(CSV_DIR, f"{safe_name}.csv")
        df.drop(columns=['Оценен']).to_csv(csv_filename, index=False, encoding='utf-8-sig', sep='\t')
        
        all_companies_stats.append({
            'name': company_name,
            'rating': final_rating,
            'collected': len(df),
            'total': final_total,
            'url': url
        })
        print(f"  ✅ Сохранено: {company_name} ({len(df)} шт.)")
    else:
        print("  ❌ Отзывы не были собраны.")

def main():
    prepare_directories()
    
    input_file = 'links.txt'
    if not os.path.exists(input_file):
        with open(input_file, 'w', encoding='utf-8') as f: f.write("# Ссылки сюда\n")
        print(f"Создан файл {input_file}.")
        return

    with open(input_file, 'r', encoding='utf-8') as f:
        urls = [l.strip() for l in f if l.strip() and not l.startswith('#')]

    if not urls: return

    for i, url in enumerate(urls, 1):
        print(f"\n[{i}/{len(urls)}] Сбор: {url}")
        get_reviews(url)
        if i < len(urls): time.sleep(random.randint(3, 7))

    create_summary_report()

if __name__ == "__main__":
    main()