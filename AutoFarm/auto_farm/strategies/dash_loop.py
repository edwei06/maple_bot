import random
from typing import Tuple, Union, List

from ..core.timing import random_sleep
from ..core.input_win import press_key
from ..core.keys import (
    SCAN_CODE_LEFT, SCAN_CODE_RIGHT, SCAN_CODE_MAP,
    SCAN_CODE_D, SCAN_CODE_F, SCAN_CODE_A, SCAN_CODE_G, SCAN_CODE_SPACE,
)
from ..actions.movement import turn, double_dash
from .base import BaseStrategy

CountSpec = Union[int, List[int]]

# 誤按時可能按到的鄰近按鍵
_MISPRESS_KEYS = [SCAN_CODE_A, SCAN_CODE_G, SCAN_CODE_F, SCAN_CODE_SPACE]


def _count_from(spec: CountSpec, default_min: int = 2, default_max: int = 3) -> int:
    """將整數或 [min, max] 轉換為實際次數。"""
    if isinstance(spec, list) and len(spec) == 2:
        return random.randint(int(spec[0]), int(spec[1]))
    try:
        return int(spec)
    except Exception:
        return random.randint(default_min, default_max)


class DashLoopStrategy(BaseStrategy):
    """
    小型地圖：基於 roam 思路做左右往返。
    規則：向某方向連續 **double_dash X 次**，再向反方向 **double_dash Y 次**，如此往復。
    支援在 double_dash 之間「隨機放置放置物/技能鍵」。
    支援副攻擊鍵、誤按模擬、節奏變化。

    [v8] 新增視覺系統整合：
    - 偵測怪物分布 → 優先往怪物方向衝刺
    - 無怪物時 → 短暫人類式等待（不空揮）
    - 偵測互動物品 → 自動按互動鍵撿取
    - 所有視覺行為皆為可選：無模板時退回原始邏輯

    參數於 profiles.json 的 `dash_loop` 與 `vision` 區塊設定。
    """

    def run(self, config: dict, current_layer: int) -> Tuple[bool, int]:
        dl = config.get('dash_loop', {})

        # ── 視覺系統（可能為 None） ──
        vision = config.get('_vision')

        # 來回循環數（一次包含右段與左段）
        cycles = int(dl.get('cycles', 4))

        # 每側 double_dash 次數（左右可各自設定；相容 per_side_dashes 作為左右共用）
        right_spec = dl.get('right_double_dashes', dl.get('per_side_dashes', [2, 3]))
        left_spec  = dl.get('left_double_dashes',  dl.get('per_side_dashes', [2, 3]))

        # 節奏控制
        between_dd = dl.get('between_double_dashes_delay', [
            config.get('roaming_delay_min', 0.35),
            config.get('roaming_delay_max', 0.55),
        ])
        between_sides = dl.get('between_sides_delay', [0.3, 0.5])

        # 轉向猶豫
        hesitation_max = config.get('turn_hesitation_max', 0.0)

        # 攻擊模擬參數
        secondary_attack_prob = config.get('secondary_attack_probability', 0.0)
        mispress_prob = config.get('mispress_probability', 0.0)

        # 視覺參數
        vision_cfg = config.get('vision', {})
        item_interact_key = vision_cfg.get('item_interact_key', 'c')
        item_interact_delay = vision_cfg.get('item_interact_delay', [0.3, 0.8])
        no_monster_wait = vision_cfg.get('no_monster_wait', [0.8, 2.5])
        no_monster_max_idle = int(vision_cfg.get('no_monster_max_idle_cycles', 3))
        vision_check_chance = vision_cfg.get('vision_check_chance', 0.6)

        # 在 dash 之間隨機放置放置物（可選）
        deploy_cfg = dl.get('deployables')
        deploy_cd = 0  # 冷卻（以「double_dash 次數」為單位）

        # 視覺統計
        idle_cycles = 0  # 連續無怪物閒置計數

        def maybe_place_deployable():
            nonlocal deploy_cd
            if not deploy_cfg:
                return
            keys = [k for k in deploy_cfg.get('keys', []) if k in SCAN_CODE_MAP]
            if not keys:
                return
            chance = float(deploy_cfg.get('chance', 0.0))
            press_delay = deploy_cfg.get('press_delay', [
                config.get('action_delay_min', 0.4),
                config.get('action_delay_max', 0.7),
            ])
            min_interval = int(deploy_cfg.get('min_interval_dashes', 0))

            if random.random() < 0.2:
                sc = SCAN_CODE_MAP['g']
                random_sleep(press_delay[0], press_delay[1])
                press_key(sc)
                random_sleep(press_delay[0], press_delay[1])
            if random.random() < 0.1:
                sc = SCAN_CODE_MAP['f']
                random_sleep(press_delay[0], press_delay[1])
                press_key(sc)
                random_sleep(press_delay[0], press_delay[1])
            if random.random() < 0.35:
                random_sleep(press_delay[0], press_delay[1])
                sc = SCAN_CODE_MAP['shift']
                press_key(sc)
                random_sleep(press_delay[0], press_delay[1])

            # 冷卻處理
            if deploy_cd > 0:
                deploy_cd -= 1
                return

            # 機率觸發
            if random.random() < chance:
                key = random.choice(keys)
                sc = SCAN_CODE_MAP[key]
                random_sleep(press_delay[0], press_delay[1])
                print(f"    - 在 dash 間插入放置物鍵 '{key}'")
                press_key(sc)
                random_sleep(press_delay[0], press_delay[1])
                deploy_cd = max(min_interval, 0)

        def maybe_filler_attack():
            """在 dash 之間偶爾插入額外攻擊鍵（主攻 D 或副攻 F），模擬人類補刀。"""
            if random.random() < secondary_attack_prob:
                print("      - 插入副攻擊鍵 F")
                press_key(SCAN_CODE_F)
                random_sleep(0.05, 0.15)

        def maybe_mispress():
            """偶爾按錯按鍵，模擬人類失誤。"""
            if random.random() < mispress_prob:
                wrong_key = random.choice(_MISPRESS_KEYS)
                print("      - [誤按] 按錯按鍵!")
                press_key(wrong_key)
                random_sleep(0.05, 0.15)

        # ── 視覺輔助函式 ──

        def try_pick_items():
            """檢查視覺系統是否偵測到互動物品，若有則嘗試撿取。"""
            if not vision or not vision.enabled:
                return
            state = vision.get_state()
            if state.has_items:
                print(f"  -> [Vision] 偵測到 {state.item_count} 個物品，嘗試互動")
                if item_interact_key in SCAN_CODE_MAP:
                    press_key(SCAN_CODE_MAP[item_interact_key])
                    random_sleep(item_interact_delay[0], item_interact_delay[1])

        def check_monsters_before_side() -> bool:
            """衝刺前檢查怪物。回傳 True 表示應繼續，False 表示建議等待。

            模擬人類行為：偶爾看一下螢幕，沒怪物時短暫停頓。
            """
            nonlocal idle_cycles
            if not vision or not vision.enabled:
                return True  # 無視覺 → 照常執行

            # 不是每次都檢查（更像人類：不會每秒都盯著螢幕看）
            if random.random() > vision_check_chance:
                return True

            state = vision.get_state()

            # 狀態太舊（>3s），視為無效
            if state.age > 3.0:
                return True

            if state.has_monsters:
                idle_cycles = 0
                return True
            else:
                idle_cycles += 1
                if idle_cycles <= no_monster_max_idle:
                    # 人類行為：沒看到怪物，短暫停頓「看看螢幕」
                    print(f"  -> [Vision] 未偵測到怪物，短暫等待... "
                          f"({idle_cycles}/{no_monster_max_idle})")
                    random_sleep(no_monster_wait[0], no_monster_wait[1])

                    # 重新掃描一次
                    state = vision.scan_once()
                    if state.has_monsters:
                        idle_cycles = 0
                        return True
                    # 即使沒怪也繼續（可能掃描不到、怪在盲區）
                    return True
                else:
                    # 連續太多次無怪物 → 重置計數繼續（避免永久卡住）
                    idle_cycles = 0
                    return True

        def decide_side_order():
            """根據視覺判斷怪物分布，決定先往哪邊衝刺。

            回傳 (first_dir, first_spec, second_dir, second_spec)。
            """
            if not vision or not vision.enabled:
                return (SCAN_CODE_RIGHT, right_spec, SCAN_CODE_LEFT, left_spec)

            # 不是每次都依視覺（更自然，避免過於機械化）
            if random.random() > 0.5:
                return (SCAN_CODE_RIGHT, right_spec, SCAN_CODE_LEFT, left_spec)

            state = vision.get_state()
            direction = state.monster_direction

            if direction == "left":
                print("  -> [Vision] 怪物偏左，先往左衝刺")
                return (SCAN_CODE_LEFT, left_spec, SCAN_CODE_RIGHT, right_spec)
            elif direction == "right":
                print("  -> [Vision] 怪物偏右，先往右衝刺")
                return (SCAN_CODE_RIGHT, right_spec, SCAN_CODE_LEFT, left_spec)
            else:
                # both / none → 隨機
                if random.random() < 0.5:
                    return (SCAN_CODE_RIGHT, right_spec, SCAN_CODE_LEFT, left_spec)
                else:
                    return (SCAN_CODE_LEFT, left_spec, SCAN_CODE_RIGHT, right_spec)

        # ── 衝刺執行 ──

        def run_side(direction_sc: int, dash_spec: CountSpec):
            """執行單側的衝刺序列。"""
            turn(direction_sc, config, is_extended=True)
            if hesitation_max > 0:
                random_sleep(0.0, hesitation_max)

            n_dashes = _count_from(dash_spec)
            for i in range(n_dashes):
                maybe_mispress()
                double_dash()
                maybe_filler_attack()
                maybe_place_deployable()
                random_sleep(between_dd[0], between_dd[1])

                # 在 dash 之間偶爾檢查物品（人類會邊打邊撿）
                if i < n_dashes - 1 and random.random() < 0.15:
                    try_pick_items()

        # ── 主循環 ──

        for _ in range(cycles):
            # 視覺：衝刺前檢查怪物
            check_monsters_before_side()

            # 視覺：根據怪物分布決定衝刺順序
            dir1, spec1, dir2, spec2 = decide_side_order()

            run_side(dir1, spec1)
            random_sleep(between_sides[0], between_sides[1])

            # 換方向前再次檢查
            check_monsters_before_side()

            run_side(dir2, spec2)
            random_sleep(between_sides[0], between_sides[1])

            # 每輪結束時檢查物品
            try_pick_items()

        # 不變更樓層，也不觸發跑圖
        return False, current_layer
