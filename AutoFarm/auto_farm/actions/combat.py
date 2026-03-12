import random

from ..core.timing import random_sleep
from ..core.input_win import press_key
from ..core.keys import (
    SCAN_CODE_A, SCAN_CODE_G, SCAN_CODE_SPACE,
    SCAN_CODE_D, SCAN_CODE_F, SCAN_CODE_LEFT, SCAN_CODE_RIGHT,
)
from .movement import turn

# 誤按時可能按到的鄰近按鍵（鍵盤上靠近 D/F 的鍵）
_MISPRESS_KEYS = [SCAN_CODE_A, SCAN_CODE_G, SCAN_CODE_F, SCAN_CODE_SPACE]


def attempt_aoe_skill(config: dict):
    if random.random() < config.get('aoe_skill_probability', 0):
        skill_to_use = random.choice([SCAN_CODE_A, SCAN_CODE_G])
        skill_char = 'A' if skill_to_use == SCAN_CODE_A else 'G'
        print(f"    - 隨機技能: 嘗試使用技能 {skill_char}")
        press_key(skill_to_use)
        random_sleep(config.get('action_delay_min', 0.5), config.get('action_delay_max', 1.0))


def _single_attack(config: dict):
    """單次攻擊動作：可能衝刺、誤按、主/副攻擊、AOE。"""
    # 衝刺攻擊
    if random.random() < config.get('dash_attack_probability', 0):
        print("      - 隨機動作: 衝刺攻擊!")
        press_key(SCAN_CODE_SPACE)
        random_sleep(0.1, 0.2)

    # 誤按模擬
    if random.random() < config.get('mispress_probability', 0.0):
        # 選一個不是當前主攻鍵的鄰近按鍵
        wrong_key = random.choice([k for k in _MISPRESS_KEYS if k != SCAN_CODE_D])
        print("      - [誤按] 按錯按鍵!")
        press_key(wrong_key)
        random_sleep(0.05, 0.15)

    # 主攻擊 or 副攻擊
    if random.random() < config.get('secondary_attack_probability', 0.0):
        print("      - 使用副攻擊鍵 F")
        press_key(SCAN_CODE_F)
    else:
        press_key(SCAN_CODE_D)

    # AOE 技能
    attempt_aoe_skill(config)


def _attack_sequence(attack_count: int, config: dict):
    """執行一組攻擊序列，支援 burst 節奏模式。"""
    burst_enabled = config.get('attack_burst_enabled', False)

    if not burst_enabled:
        # 原始行為：每次攻擊間隔 attack_delay
        for _ in range(attack_count):
            _single_attack(config)
            random_sleep(config.get('attack_delay_min', 0.4), config.get('attack_delay_max', 0.7))
        return

    # Burst 模式：分組連擊，組內短延遲，組間長停頓
    attacks_done = 0
    while attacks_done < attack_count:
        burst_size = min(
            random.randint(
                config.get('attack_burst_size_min', 2),
                config.get('attack_burst_size_max', 4),
            ),
            attack_count - attacks_done,
        )

        for i in range(burst_size):
            _single_attack(config)
            attacks_done += 1
            if i < burst_size - 1:
                # 組內短延遲
                random_sleep(
                    config.get('attack_burst_internal_delay_min', 0.1),
                    config.get('attack_burst_internal_delay_max', 0.25),
                )

        # 組間長停頓（還有剩餘攻擊才停頓）
        if attacks_done < attack_count:
            print("      - [節奏] 短暫停頓...")
            random_sleep(
                config.get('attack_burst_pause_min', 0.8),
                config.get('attack_burst_pause_max', 1.5),
            )


def clear_mobs_routine(config: dict):
    print("  -> 開始執行清怪流程...")

    first_direction = random.choice([(SCAN_CODE_LEFT, True), (SCAN_CODE_RIGHT, True)])
    second_direction = (SCAN_CODE_RIGHT, True) if first_direction[0] == SCAN_CODE_LEFT else (SCAN_CODE_LEFT, True)

    hesitation_max = config.get('turn_hesitation_max', 0.0)

    # 第一方向
    print(f"    - 轉向 {'左' if first_direction[0] == SCAN_CODE_LEFT else '右'}")
    turn(first_direction[0], config, is_extended=first_direction[1])
    if hesitation_max > 0:
        random_sleep(0.0, hesitation_max)

    attack_count = random.randint(config.get('attack_count_min', 2), config.get('attack_count_max', 4))
    print(f"    - 進行 {attack_count} 次攻擊")
    _attack_sequence(attack_count, config)

    # 第二方向
    print(f"    - 轉向 {'左' if second_direction[0] == SCAN_CODE_LEFT else '右'}")
    turn(second_direction[0], config, is_extended=second_direction[1])
    if hesitation_max > 0:
        random_sleep(0.0, hesitation_max)

    attack_count = random.randint(config.get('attack_count_min', 2), config.get('attack_count_max', 4))
    print(f"    - 進行 {attack_count} 次攻擊")
    _attack_sequence(attack_count, config)

    print("  -> 清怪流程結束")
