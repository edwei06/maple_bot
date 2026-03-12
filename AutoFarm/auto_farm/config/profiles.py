import os
import json


def load_profiles():
    """載入所有設定檔，如果檔案不存在則建立一個預設的"""
    profiles_filename = 'profiles.json'
    if not os.path.exists(profiles_filename):
        print(f"[警告] 找不到 {profiles_filename}，將建立預設設定檔。")
        default_profiles = {
            "小圖-來回衝刺": {
                "profile_comment": "小地圖，只靠 double dash 來回清怪。",
                "strategy": "dash_loop",
                "layer_count": 1,
                "summon_skills": {"place_on_layer": 1, "keys": ["2"]},
                "timed_skills": [
                    {"key": "2", "interval": [58, 68], "comment": "放置技能，冷卻56秒"}
                ],
                "chance_skills": [
                    {"key": "g", "chance": 0.2},
                    {"key": "f", "chance": 0.1},
                    {"key": "shift", "chance": 0.35}
                ],
                "dash_loop": {
                    "cycles": 6,
                    "right_double_dashes": [2, 3],
                    "left_double_dashes": [2, 3],
                    "between_double_dashes_delay": [0.35, 0.55],
                    "between_sides_delay": [0.3, 0.5]
                },
                "vision": {
                    "enabled": False,
                    "game_window_title": "",
                    "templates_dir": "templates",
                    "scan_interval": 0.8,
                    "default_threshold": 0.75,
                    "monster_threshold": 0.75,
                    "item_threshold": 0.80,
                    "multi_scale": False,
                    "item_interact_key": "z",
                    "item_interact_delay": [0.3, 0.8],
                    "no_monster_wait": [0.8, 2.5],
                    "no_monster_max_idle_cycles": 3,
                    "vision_check_chance": 0.6
                },
                "turn_duration_min": 0.08, "turn_duration_max": 1,
                "action_delay_min": 0.45, "action_delay_max": 0.7,
                "landing_delay_min": 0.9, "landing_delay_max": 1.2,
                "turn_hesitation_max": 0.3,
                "secondary_attack_probability": 0.12,
                "mispress_probability": 0.03,
                "town_recall_seconds": 0,
                "town_recall_key": "j",
                "discord": {
                    "webhook_url": "",
                    "notify_on_recall": True
                },
            },
        }
        with open(profiles_filename, 'w', encoding='utf-8') as f:
            json.dump(default_profiles, f, indent=2, ensure_ascii=False)
        return default_profiles
    else:
        with open(profiles_filename, 'r', encoding='utf-8') as f:
            print(f"[資訊] 已成功載入 {profiles_filename}")
            return json.load(f)


def select_profile(profiles):
    """提供選單讓使用者選擇要使用的 Profile，回傳 (name, config)"""
    profile_names = list(profiles.keys())

    # 只有一個 profile 時直接選用
    if len(profile_names) == 1:
        name = profile_names[0]
        print(f"[資訊] 只有一個設定檔，自動選擇: 【{name}】")
        return name, profiles[name]

    print("請選擇要使用的地圖設定 (Profile):")
    for i, name in enumerate(profile_names):
        print(f"  [{i+1}] {name} ({profiles[name].get('profile_comment', '')})")

    choice = -1
    while choice < 1 or choice > len(profile_names):
        try:
            choice = int(input(f"請輸入選擇 [1-{len(profile_names)}]: "))
        except ValueError:
            print("輸入無效，請輸入數字。")

    chosen_profile_name = profile_names[choice - 1]
    config = profiles[chosen_profile_name]
    print(f"您已選擇: 【{chosen_profile_name}】")
    return chosen_profile_name, config
