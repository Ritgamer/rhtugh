import math
import random
import sys
import pygame

# ------------- Config -------------
WIDTH, HEIGHT = 900, 600
FPS = 60

PLAYER_BASE_SPEED = 4.0
PLAYER_SIZE = 28
PLAYER_MAX_HP = 100

STAR_SIZE = 12
ENEMY_SIZE = 26

XP_PER_STAR = 5
INVULN_TIME = 800  # ms after taking damage

# Level scaling
SPEED_GAIN_PER_LEVEL = 0.25
SPAWN_BASE_INTERVAL = 1400  # ms
SPAWN_MIN_INTERVAL = 350
SPAWN_STEP_PER_LEVEL = 70
ENEMY_SPEED_BASE = 2.2
ENEMY_SPEED_STEP = 0.15
DAMAGE_BASE = 12
DAMAGE_STEP = 1

# ------------- Helpers -------------
def clamp(v, lo, hi):
    return max(lo, min(hi, v))

def circle_rect_collision(cx, cy, cr, rx, ry, rw, rh):
    # minimum distance from circle center to rect
    nx = clamp(cx, rx, rx + rw)
    ny = clamp(cy, ry, ry + rh)
    dx, dy = cx - nx, cy - ny
    return dx * dx + dy * dy <= cr * cr

# ------------- Entities -------------
class Player:
    def __init__(self):
        self.r = PLAYER_SIZE // 2
        self.x = WIDTH // 2
        self.y = HEIGHT // 2
        self.level = 1
        self.xp = 0
        self.next_xp = self.calc_next_xp()
        self.hp = PLAYER_MAX_HP
        self.alive = True
        self.invuln_until = 0

    def calc_next_xp(self):
        # Simple escalating curve: 20, 35, 55, 80, ...
        # xp_needed(level) = 15 + level*5 + triangular(level-1)
        return 15 + self.level * 5 + (self.level - 1) * self.level // 2

    @property
    def speed(self):
        return PLAYER_BASE_SPEED + (self.level - 1) * SPEED_GAIN_PER_LEVEL

    def move(self, keys):
        dx = (keys[pygame.K_RIGHT] or keys[pygame.K_d]) - (keys[pygame.K_LEFT] or keys[pygame.K_a])
        dy = (keys[pygame.K_DOWN]  or keys[pygame.K_s]) - (keys[pygame.K_UP]   or keys[pygame.K_w])
        # normalize diagonal
        mag = math.hypot(dx, dy)
        if mag:
            dx, dy = dx / mag, dy / mag
        self.x += dx * self.speed
        self.y += dy * self.speed
        self.x = clamp(self.x, self.r, WIDTH - self.r)
        self.y = clamp(self.y, self.r, HEIGHT - self.r)

    def gain_xp(self, amount):
        self.xp += amount
        leveled = False
        while self.xp >= self.next_xp:
            self.xp -= self.next_xp
            self.level += 1
            self.next_xp = self.calc_next_xp()
            self.hp = PLAYER_MAX_HP  # full heal on level up
            leveled = True
        return leveled

    def take_damage(self, dmg, now_ms):
        if now_ms < self.invuln_until:
            return False
        self.hp -= dmg
        self.invuln_until = now_ms + INVULN_TIME
        if self.hp <= 0:
            self.alive = False
        return True

    def draw(self, surf, now_ms):
        # Flicker while invulnerable
        invuln = now_ms < self.invuln_until
        color = (60, 180, 255) if not invuln or (now_ms // 80) % 2 == 0 else (200, 230, 255)
        pygame.draw.circle(surf, color, (int(self.x), int(self.y)), self.r)
        # direction indicator (tiny line)
        pygame.draw.circle(surf, (15, 60, 120), (int(self.x), int(self.y)), 3)

class Star:
    def __init__(self):
        margin = 30
        self.x = random.randint(margin, WIDTH - margin)
        self.y = random.randint(margin, HEIGHT - margin)
        self.r = STAR_SIZE // 2
        self.alive = True

    def draw(self, surf):
        pygame.draw.rect(surf, (255, 225, 90),
                         pygame.Rect(int(self.x - self.r), int(self.y - self.r), STAR_SIZE, STAR_SIZE))
        # sparkle cross
        pygame.draw.line(surf, (255, 255, 200), (self.x - 8, self.y), (self.x + 8, self.y), 2)
        pygame.draw.line(surf, (255, 255, 200), (self.x, self.y - 8), (self.x, self.y + 8), 2)

class Enemy:
    def __init__(self, level):
        self.size = ENEMY_SIZE
        self.r = self.size // 2
        # spawn from edges
        side = random.choice(["top", "bottom", "left", "right"])
        if side == "top":
            self.x, self.y = random.randint(0, WIDTH), -self.r - 2
        elif side == "bottom":
            self.x, self.y = random.randint(0, WIDTH), HEIGHT + self.r + 2
        elif side == "left":
            self.x, self.y = -self.r - 2, random.randint(0, HEIGHT)
        else:
            self.x, self.y = WIDTH + self.r + 2, random.randint(0, HEIGHT)

        self.speed = ENEMY_SPEED_BASE + (level - 1) * ENEMY_SPEED_STEP
        self.dmg = DAMAGE_BASE + (level - 1) * DAMAGE_STEP
        self.alive = True

    def update(self, player: Player):
        # home in on player
        dx, dy = player.x - self.x, player.y - self.y
        mag = math.hypot(dx, dy) or 1
        self.x += (dx / mag) * self.speed
        self.y += (dy / mag) * self.speed

    def draw(self, surf):
        rect = pygame.Rect(int(self.x - self.r), int(self.y - self.r), self.size, self.size)
        pygame.draw.rect(surf, (240, 80, 80), rect)
        pygame.draw.rect(surf, (140, 20, 20), rect, 2)

# ------------- Game -------------
class Game:
    def __init__(self):
        pygame.init()
        pygame.display.set_caption("Level Up - Pygame Mini")
        self.screen = pygame.display.set_mode((WIDTH, HEIGHT))
        self.clock = pygame.time.Clock()
        self.font = pygame.font.SysFont("consolas", 20)
        self.big = pygame.font.SysFont("consolas", 48, bold=True)
        self.reset()

    def reset(self):
        self.player = Player()
        self.stars = [Star() for _ in range(3)]
        self.enemies = []
        self.score = 0
        self.paused = False
        self.game_over = False
        self.last_spawn = 0  # ms
        self.flash_text = ""
        self.flash_until = 0

    def spawn_enemy_if_needed(self, now_ms):
        interval = max(SPAWN_MIN_INTERVAL, SPAWN_BASE_INTERVAL - (self.player.level - 1) * SPAWN_STEP_PER_LEVEL)
        if now_ms - self.last_spawn >= interval:
            self.enemies.append(Enemy(self.player.level))
            self.last_spawn = now_ms

    def check_collisions(self, now_ms):
        # stars
        for s in self.stars:
            if not s.alive: 
                continue
            if circle_rect_collision(self.player.x, self.player.y, self.player.r,
                                     s.x - s.r, s.y - s.r, STAR_SIZE, STAR_SIZE):
                s.alive = False
                self.score += 10
                leveled = self.player.gain_xp(XP_PER_STAR)
                if leveled:
                    self.flash("LEVEL UP!", now_ms)
        # respawn collected stars
        missing = sum(1 for s in self.stars if not s.alive)
        for _ in range(missing):
            self.stars.remove(next(s for s in self.stars if not s.alive))
            self.stars.append(Star())

        # enemies
        for e in self.enemies:
            if not e.alive:
                continue
            if circle_rect_collision(self.player.x, self.player.y, self.player.r,
                                     e.x - e.r, e.y - e.r, e.size, e.size):
                if self.player.take_damage(e.dmg, now_ms):
                    self.flash(f"-{e.dmg} HP", now_ms)
                # knockback a bit
                dx, dy = self.player.x - e.x, self.player.y - e.y
                mag = math.hypot(dx, dy) or 1
                e.x += -(dx / mag) * 14
                e.y += -(dy / mag) * 14

    def flash(self, text, now_ms, dur=900):
        self.flash_text = text
        self.flash_until = now_ms + dur

    def draw_hud(self, surf):
        # XP bar
        bar_w, bar_h = 260, 18
        x, y = 20, 20
        pygame.draw.rect(surf, (40, 40, 60), (x - 2, y - 2, bar_w + 4, bar_h + 4), border_radius=6)
        pygame.draw.rect(surf, (25, 25, 40), (x, y, bar_w, bar_h), border_radius=6)
        xp_ratio = clamp(self.player.xp / max(1, self.player.next_xp), 0, 1)
        pygame.draw.rect(surf, (100, 200, 255), (x, y, int(bar_w * xp_ratio), bar_h), border_radius=6)
        txt = self.font.render(f"LV {self.player.level}  XP {self.player.xp}/{self.player.next_xp}", True, (230, 240, 255))
        surf.blit(txt, (x + 6, y - 22))

        # HP bar
        hp_w, hp_h = 200, 16
        hx, hy = 20, 60
        pygame.draw.rect(surf, (40, 40, 60), (hx - 2, hy - 2, hp_w + 4, hp_h + 4), border_radius=6)
        pygame.draw.rect(surf, (25, 25, 40), (hx, hy, hp_w, hp_h), border_radius=6)
        hp_ratio = clamp(self.player.hp / PLAYER_MAX_HP, 0, 1)
        pygame.draw.rect(surf, (120, 230, 120), (hx, hy, int(hp_w * hp_ratio), hp_h), border_radius=6)
        txt2 = self.font.render(f"HP {self.player.hp}/{PLAYER_MAX_HP}", True, (230, 255, 230))
        surf.blit(txt2, (hx + 6, hy - 20))

        # Score
        score_txt = self.font.render(f"Score: {self.score}", True, (230, 230, 230))
        surf.blit(score_txt, (WIDTH - 150, 20))

    def draw_flash(self, surf, now_ms):
        if now_ms < self.flash_until and self.flash_text:
            alpha = int(255 * (self.flash_until - now_ms) / 900)
            alpha = clamp(alpha, 0, 255)
            surface = self.big.render(self.flash_text, True, (255, 255, 255))
            surface.set_alpha(alpha)
            rect = surface.get_rect(center=(WIDTH // 2, 80))
            surf.blit(surface, rect)

    def draw_bg(self, surf, now_ms):
        # subtle moving grid
        surf.fill((18, 20, 28))
        grid = 40
        offset = (now_ms // 16) % grid
        for x in range(-grid, WIDTH + grid, grid):
            pygame.draw.line(surf, (24, 26, 36), (x + offset, 0), (x + offset, HEIGHT))
        for y in range(-grid, HEIGHT + grid, grid):
            pygame.draw.line(surf, (24, 26, 36), (0, y + offset), (WIDTH, y + offset))

    def handle_input(self):
        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                pygame.quit(); sys.exit()
            if event.type == pygame.KEYDOWN:
                if event.key == pygame.K_ESCAPE:
                    pygame.quit(); sys.exit()
                if event.key == pygame.K_p and not self.game_over:
                    self.paused = not self.paused
                if event.key == pygame.K_r and self.game_over:
                    self.reset()

    def update(self, now_ms):
        keys = pygame.key.get_pressed()
        if not self.game_over and not self.paused:
            self.player.move(keys)
            self.spawn_enemy_if_needed(now_ms)
            for e in self.enemies:
                e.update(self.player)
            self.check_collisions(now_ms)
            if not self.player.alive:
                self.game_over = True

    def draw(self, now_ms):
        self.draw_bg(self.screen, now_ms)
        for s in self.stars:
            s.draw(self.screen)
        for e in self.enemies:
            e.draw(self.screen)
        self.player.draw(self.screen, now_ms)
        self.draw_hud(self.screen)
        self.draw_flash(self.screen, now_ms)

        if self.paused and not self.game_over:
            t = self.big.render("PAUSED (P to resume)", True, (255, 255, 255))
            self.screen.blit(t, t.get_rect(center=(WIDTH//2, HEIGHT//2)))

        if self.game_over:
            over = self.big.render("GAME OVER", True, (255, 230, 230))
            tip  = self.font.render("Press R to restart or ESC to quit", True, (230, 230, 230))
            self.screen.blit(over, over.get_rect(center=(WIDTH//2, HEIGHT//2 - 20)))
            self.screen.blit(tip, tip.get_rect(center=(WIDTH//2, HEIGHT//2 + 28)))

        pygame.display.flip()

    def run(self):
        while True:
            dt = self.clock.tick(FPS)
            now_ms = pygame.time.get_ticks()
            self.handle_input()
            self.update(now_ms)
            self.draw(now_ms)

if __name__ == "__main__":
    Game().run()
