import random
import json
import time

from .config.profiles import load_profiles, select_profile
from .core.keys import SCAN_CODE_V, SCAN_CODE_MAP
from .core.timing import random_sleep, sleep_quick
from .core.input_win import press_key
from .actions.movement import drop_down
from .core.hotkeys import StopRequested
from .strategies import get_strategy


def _init_vision(config: dict):
    """初始化視覺系統（若設定有啟用且相依套件已安裝）。回傳 VisionSystem 或 None。"""
    vision_cfg = config.get('vision')
    if not vision_cfg or not vision_cfg.get('enabled', False):
        return None

    try:
        from .vision import VisionSystem
        vision = VisionSystem(vision_cfg)
        if vision.enabled:
            vision.start()
            return vision
        else:
            print("[Vision] 視覺系統初始化後判定為未啟用（可能缺少模板或套件）")
            return None
    except Exception as e:
        print(f"[Vision] 初始化失敗: {e}")
        return None


def _notify_discord(config: dict, elapsed: float, cycle_count: int):
    """回城後發送 Discord webhook 通知。"""
    discord_cfg = config.get('discord', {})
    if not discord_cfg.get('notify_on_recall') or not discord_cfg.get('webhook_url'):
        return
    try:
        from .notifications.discord import send_discord_notification
        mins = int(elapsed // 60)
        msg = f"[AutoFarm] Bot 已回城（掛機 {mins} 分鐘, {cycle_count} 輪）"
        if send_discord_notification(discord_cfg['webhook_url'], msg):
            print("[Discord] 通知已發送")
    except Exception as e:
        print(f"[Discord] 通知失敗: {e}")


def _init_timed_skills(config: dict):
    """初始化定時技能的計時器狀態，注入到 config['_timed_skills_state']。"""
    now = time.monotonic()
    config['_bot_start_time'] = now

    timed_skills = config.get('timed_skills', [])
    timed_state = {}
    for skill in timed_skills:
        key = skill.get('key', '')
        if not key:
            continue
        interval = skill.get('interval', [60, 70])
        # 首次施放：啟動後 3~8 秒內（讓角色先站定）
        timed_state[key] = {
            'interval': interval,
            'next_cast': now + random.uniform(3, 8),
        }
        print(f"  [定時技能] '{key}' 間隔 {interval[0]}~{interval[1]}s")

    config['_timed_skills_state'] = timed_state


def run_bot(profile_name: str, config: dict):
    """以指定 profile 執行 bot 主迴圈。由 GUI 或 CLI 呼叫。"""

    config_defaults = json.loads(json.dumps(config))  # 深拷貝

    strategy_name = config.get('strategy', 'default')
    strategy = get_strategy(strategy_name)
    print(f"[策略] 使用: {strategy_name}")

    # ── 定時技能初始化 ──
    _init_timed_skills(config)

    # ── 視覺系統初始化 ──
    vision = _init_vision(config)
    if vision:
        config['_vision'] = vision
        print("[Vision] 視覺系統已啟動並注入策略")
    else:
        config['_vision'] = None

    current_layer = 1
    layer_count = config.get('layer_count', 1)

    # 回城時間
    recall_seconds = config.get('town_recall_seconds', 0)
    if recall_seconds > 0:
        print(f"[回城] 將在 {recall_seconds} 秒後自動回城")

    print("=" * 40)
    print(f" Profile: {profile_name}")
    print(" 全自動掛機腳本已啟動 (v9 | F12 即時停止)")
    print("=" * 40)
    for i in range(5, 0, -1):
        print(f"{i}...")
        sleep_quick(1)

    cycle_count = 0
    next_break_cycle = random.randint(
        config.get('micro_break_cycle_min', 8),
        config.get('micro_break_cycle_max', 15),
    )

    while True:
        try:
            cycle_count += 1
            print(f"===== 第 {cycle_count} 輪循環 | 當前樓層: {current_layer}/{layer_count} =====")

            # — 微休息：模擬人類短暫停頓（看螢幕、思考等）
            if cycle_count >= next_break_cycle:
                duration_min = config.get('micro_break_duration_min', 2.0)
                duration_max = config.get('micro_break_duration_max', 7.0)
                print("  -> [微休息] 暫停中...")
                random_sleep(duration_min, duration_max)
                next_break_cycle = cycle_count + random.randint(
                    config.get('micro_break_cycle_min', 8),
                    config.get('micro_break_cycle_max', 15),
                )

            # — A) 依樓層放置召喚物（若設定有啟用）
            summon_info = config.get("summon_skills")
            if summon_info and summon_info.get("place_on_layer") == current_layer:
                print("  -> 執行放置召喚物流程...")
                keys_to_press = summon_info.get("keys", [])
                for key_char in keys_to_press:
                    if key_char in SCAN_CODE_MAP:
                        print(f"    - 放置召喚物: 按下按鍵 '{key_char}'")
                        press_key(SCAN_CODE_MAP[key_char])
                        random_sleep(config['action_delay_min'], config['action_delay_max'])
                    else:
                        print(f"    - [警告] 設定中的按鍵 '{key_char}' 未在 SCAN_CODE_MAP 找到。")
                summon_info["place_on_layer"] = -1

            # — B) 【策略】清怪/跑圖/來回衝刺等客製化流程
            roamed, new_layer = strategy.run(config, current_layer)
            if roamed:
                current_layer = new_layer
                if config.get("summon_skills") and config_defaults.get("summon_skills"):
                    config["summon_skills"]["place_on_layer"] = config_defaults["summon_skills"].get("place_on_layer", -1)
                random_sleep(1.0, 1.5)
                continue

            # — C) 依樓層移動（上/下樓）
            if current_layer == 1:
                if layer_count > 1:
                    print("  -> [1樓->2樓] 向上跳躍...")
                    press_key(SCAN_CODE_V)
                    current_layer += 1
            elif current_layer == 2:
                if layer_count > 2:
                    print("  -> [2樓->3樓] 向上跳躍...")
                    press_key(SCAN_CODE_V)
                    current_layer += 1
                else:
                    print("  -> [2樓->1樓] 向下跳躍...")
                    drop_down()
                    current_layer -= 1
            elif current_layer == 3:
                print("  -> [3樓->1樓] 連續向下跳躍...")
                drop_down()
                random_sleep(config['landing_delay_min'], config['landing_delay_max'])
                drop_down()
                current_layer = 1

            # — D) 落地/動畫等待
            random_sleep(config['landing_delay_min'], config['landing_delay_max'])

            # — E) 回到第一層時重置召喚物放置樓層
            if current_layer == 1 and config.get("summon_skills") and config_defaults.get("summon_skills"):
                config["summon_skills"]["place_on_layer"] = config_defaults["summon_skills"].get("place_on_layer", -1)

            # — F) 時間制回城：超過設定秒數後按回城鍵並停止腳本
            if recall_seconds > 0:
                elapsed = time.monotonic() - config['_bot_start_time']
                if elapsed >= recall_seconds:
                    recall_key = config.get('town_recall_key', 'j').lower()
                    if recall_key in SCAN_CODE_MAP:
                        mins = int(elapsed // 60)
                        print(f"  -> [回城] 已掛機 {mins} 分鐘（{cycle_count} 輪），"
                              f"使用回城卷軸 ('{recall_key}')...")
                        random_sleep(2.5, 3.0)
                        press_key(SCAN_CODE_MAP[recall_key])
                        print("  -> [回城] 完成，腳本自動停止。")
                        _notify_discord(config, elapsed, cycle_count)
                    else:
                        print(f"  -> [警告] 回城鍵 '{recall_key}' 不在按鍵對照表中，略過回城。")
                    break

        except KeyboardInterrupt:
            print("[!] 偵測到 CTRL+C，腳本已安全停止。")
            break
        except StopRequested:
            print("[!] 停止請求，腳本已安全停止。")
            break
        except Exception as e:
            print(f"[!] 腳本因錯誤停止: {e}")
            break

    # ── 清理視覺系統 ──
    if vision:
        try:
            vision.stop()
        except Exception:
            pass


def main():
    """CLI 進入點（向下相容 auto_farm_launch.py）。"""
    profiles = load_profiles()
    chosen_profile_name, config = select_profile(profiles)
    run_bot(chosen_profile_name, config)


if __name__ == "__main__":
    main()
