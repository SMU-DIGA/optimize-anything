import OptimizeProofs.BranchSteps
import OptimizeProofs.FromTracks

/-!
The tree search of the Rust solvers, for every implementation of its rules.

`FromTracks.run` is translated from `solver-tracks/src/mip/branch.rs`. It checks each split against the
range of the column, so rules that make no sense cannot make the tree larger. Bounds, columns, split
points and the order may come from a heuristic or a neural network, and what follows holds all the same:

- a root with `N` integer points takes at most `2 N - 1` nodes (`nodes`, `root_nodes`);
- if rules only close and narrow what holds no wanted point, no wanted point is lost (`nothing_lost`);
- advice from anywhere on where to split keeps both (`steer`, `steered_faithful`, `steered_honest`).
-/

namespace OptimizeProofs.TreeDriver

open BranchSteps (Box Inside points width cut Through budget cut_covers cut_points cut_positive)
open FromTracks

variable {S N W : Type}

/-- The second box lies in the first one. -/
def Narrower : Box → Box → Prop
  | [], [] => True
  | (lo, hi) :: b, (lo', hi') :: b' => lo ≤ lo' ∧ hi' ≤ hi ∧ Narrower b b'
  | _, _ => False

/-- What the implementation of the rules has to respect. `box` gives the values that a node still allows. -/
structure Faithful (rules : Rules S N W) (box : N → Box) : Prop where
  /-- Work on a node never adds values, and leaves some for every column. -/
  narrows : ∀ s n, 0 < points (box n) → Narrower (box n) (box (rules.explore s n).2.1) ∧ 0 < points (box (rules.explore s n).2.1)
  range : ∀ s n c l h, rules.range s n c = some (l, h) → (box n)[c]? = some (l, h)
  split : ∀ s n c k a b, rules.split s n c k = some (a, b) → box a = (cut k c (box n)).1 ∧ box b = (cut k c (box n)).2

/-- What makes a verdict right. The certificate of a run lets a checker confirm it. -/
structure Honest (rules : Rules S N W) (box : N → Box) (Wanted : List Int → Prop) : Prop where
  closed : ∀ s n, (rules.explore s n).2.2 = .closed → ∀ x, Inside (box n) x → ¬Wanted x
  keeps : ∀ s n x, Inside (box n) x → Wanted x → Inside (box (rules.explore s n).2.1) x

theorem narrower_points : ∀ {a b : Box}, Narrower a b → points b ≤ points a
  | [], [], _ => Nat.le_refl _
  | (lo, hi) :: a, (lo', hi') :: b, h => by
    obtain ⟨h1, h2, h3⟩ := h
    simp only [points, width]
    exact Nat.mul_le_mul (by omega) (narrower_points h3)
  | [], _ :: _, h => by simp [Narrower] at h
  | _ :: _, [], h => by simp [Narrower] at h

theorem through {k : Int} : ∀ {c : Nat} {b : Box} {l h : Int}, b[c]? = some (l, h) → l ≤ k → k < h → Through k c b
  | _, [], _, _, e, _, _ => by simp at e
  | 0, (lo, hi) :: b, l, h, e, a, d => by simp at e; simp only [Through]; omega
  | c + 1, _ :: b, l, h, e, a, d => by simp only [List.getElem?_cons_succ] at e; exact through (c := c) e a d

/-- The rules with a counter for the nodes. -/
def counting (rules : Rules S N W) : Rules (S × Nat) N W where
  explore s n := (((rules.explore s.1 n).1, s.2 + 1), (rules.explore s.1 n).2)
  range s := rules.range s.1
  split s := rules.split s.1

theorem counting_faithful {rules : Rules S N W} {box : N → Box} (f : Faithful rules box) : Faithful (counting rules) box :=
  ⟨fun s n => f.narrows s.1 n, fun s n => f.range s.1 n, fun s n => f.split s.1 n⟩

/-- **The number of nodes.** The search ends, and has then worked on at most `2 N - 1` nodes for each open node with `N` points. -/
theorem nodes {rules : Rules S N W} {box : N → Box} (f : Faithful rules box) :
    ∀ (fuel : Nat) (s : S) (k : Nat) (stack : List N), (∀ n ∈ stack, 0 < points (box n)) → budget (fun n => points (box n)) stack < fuel →
      ∃ e s' k' rest, run (counting rules) fuel (s, k) stack = some (e, (s', k'), rest) ∧ k' ≤ k + budget (fun n => points (box n)) stack
  | 0, _, _, _, _, h => by omega
  | fuel + 1, s, k, [], _, _ => ⟨_, s, k, [], rfl, by omega⟩
  | fuel + 1, s, k, n :: stack, pos, h => by
    have p := pos n (by simp)
    have rest : ∀ m ∈ stack, 0 < points (box m) := fun m hm => pos m (by simp [hm])
    have ⟨nar, p'⟩ := f.narrows s n p
    have le := narrower_points nar
    have ranges := f.range (rules.explore s n).1 (rules.explore s n).2.1
    have splits := f.split (rules.explore s n).1 (rules.explore s n).2.1
    simp only [budget] at h ⊢
    simp only [run, counting]
    generalize rules.explore s n = r at *
    obtain ⟨s1, m, d⟩ := r
    simp only at *
    cases d with
    | closed =>
      obtain ⟨e, s', k', st, hr, hk⟩ := nodes f fuel s1 (k + 1) stack rest (by omega)
      exact ⟨e, s', k', st, hr, by omega⟩
    | stop why => exact ⟨_, s1, k + 1, _, rfl, by omega⟩
    | split c a up =>
      simp only
      cases hg : rules.range s1 m c with
      | none => exact ⟨_, s1, k + 1, _, rfl, by omega⟩
      | some v =>
        obtain ⟨l, u⟩ := v
        simp only
        by_cases bad : a < l ∨ u ≤ a
        · simp only [bad, ite_true]; exact ⟨_, s1, k + 1, _, rfl, by omega⟩
        · simp only [bad, ite_false]
          cases hs : rules.split s1 m c a with
          | none => exact ⟨_, s1, k + 1, _, rfl, by omega⟩
          | some v =>
            obtain ⟨x, y⟩ := v
            simp only
            have t := through (ranges c l u hg) (k := a) (by omega) (by omega)
            have ⟨bx, bly⟩ := splits c a x y hs
            have sum := cut_points a c _ t
            have ⟨px, py⟩ := cut_positive a c _ t p'
            rw [← bx, ← bly] at sum; rw [← bx] at px; rw [← bly] at py
            cases up with
            | true =>
              obtain ⟨e, s', k', st, hr, hk⟩ := nodes f fuel s1 (k + 1) (y :: x :: stack) (by
                intro q hq; simp only [List.mem_cons] at hq
                rcases hq with rfl | rfl | hq
                · exact py
                · exact px
                · exact rest q hq) (by simp only [budget]; omega)
              refine ⟨e, s', k', st, by simpa [counting] using hr, ?_⟩
              simp only [budget] at hk; omega
            | false =>
              obtain ⟨e, s', k', st, hr, hk⟩ := nodes f fuel s1 (k + 1) (x :: y :: stack) (by
                intro q hq; simp only [List.mem_cons] at hq
                rcases hq with rfl | rfl | hq
                · exact px
                · exact py
                · exact rest q hq) (by simp only [budget]; omega)
              refine ⟨e, s', k', st, by simpa [counting] using hr, ?_⟩
              simp only [budget] at hk; omega

/-- The counter does not change the search. -/
theorem counting_same (rules : Rules S N W) : ∀ (fuel : Nat) (s : S) (k : Nat) (stack : List N),
    (run (counting rules) fuel (s, k) stack).map (fun r => (r.1, r.2.1.1, r.2.2)) = run rules fuel s stack
  | 0, _, _, _ => rfl
  | fuel + 1, s, k, [] => rfl
  | fuel + 1, s, k, n :: stack => by
    simp only [run, counting]
    generalize rules.explore s n = r
    obtain ⟨s1, m, d⟩ := r
    simp only
    cases d with
    | closed => exact counting_same rules fuel s1 (k + 1) stack
    | stop why => rfl
    | split c a up =>
      simp only
      cases rules.range s1 m c with
      | none => rfl
      | some v =>
        simp only
        split
        · rfl
        · cases rules.split s1 m c a with
          | none => rfl
          | some v =>
            simp only
            cases up
            · exact counting_same rules fuel s1 (k + 1) (v.1 :: v.2 :: stack)
            · exact counting_same rules fuel s1 (k + 1) (v.2 :: v.1 :: stack)

/-- More fuel changes nothing, so the result is that of the loop without a limit. -/
theorem more_fuel (rules : Rules S N W) : ∀ (fuel more : Nat) (s : S) (stack : List N) (r : End W × S × List N),
    run rules fuel s stack = some r → run rules (fuel + more) s stack = some r
  | 0, _, _, _, _, h => by simp [run] at h
  | fuel + 1, more, s, [], r, h => by rw [Nat.succ_add]; simpa [run] using h
  | fuel + 1, more, s, n :: stack, r, h => by
    rw [Nat.succ_add]
    simp only [run] at h ⊢
    generalize rules.explore s n = q at *
    obtain ⟨s1, m, d⟩ := q
    cases d with
    | closed => exact more_fuel rules fuel more s1 stack r h
    | stop why => exact h
    | split c a up =>
      simp only at *
      cases hg : rules.range s1 m c with
      | none => simpa [hg] using h
      | some v =>
        simp only [hg] at h ⊢
        split
        · next b => simpa [b] using h
        · next b =>
          simp only [b, ite_false] at h
          cases hs : rules.split s1 m c a with
          | none => simpa [hs] using h
          | some v =>
            simp only [hs] at h ⊢
            cases up
            · exact more_fuel rules fuel more s1 _ r h
            · exact more_fuel rules fuel more s1 _ r h

/-- **From one root.** With `N` integer points the search ends after at most `2 N - 1` nodes. -/
theorem root_nodes {rules : Rules S N W} {box : N → Box} (f : Faithful rules box) (s : S) (root : N) (pos : 0 < points (box root)) :
    ∃ e s' k rest, run (counting rules) (2 * points (box root)) (s, 0) [root] = some (e, (s', k), rest) ∧ k ≤ 2 * points (box root) - 1 := by
  obtain ⟨e, s', k, rest, h, le⟩ := nodes f (2 * points (box root)) s 0 [root] (by simpa using pos) (by simp only [budget]; omega)
  exact ⟨e, s', k, rest, h, by simp only [budget] at le; omega⟩

/-- **Nothing is lost.** Unless a split does not fit, every wanted point is still in an open node at the end. -/
theorem nothing_lost {rules : Rules S N W} {box : N → Box} {Wanted : List Int → Prop} (f : Faithful rules box) (g : Honest rules box Wanted) :
    ∀ (fuel : Nat) (s : S) (stack : List N) (e : End W) (s' : S) (rest : List N), run rules fuel s stack = some (e, s', rest) → e ≠ .misfit →
      ∀ x, Wanted x → (∃ n ∈ stack, Inside (box n) x) → ∃ n ∈ rest, Inside (box n) x
  | 0, _, _, _, _, _, h, _ => by simp [run] at h
  | fuel + 1, s, [], e, s', rest, h, ne => by intro x _ hx; simp at hx
  | fuel + 1, s, n :: stack, e, s', rest, h, ne => by
    intro x wx hx
    have closed := g.closed s n
    have keeps := g.keeps s n x
    have splits := f.split (rules.explore s n).1 (rules.explore s n).2.1
    simp only [run] at h
    generalize rules.explore s n = r at *
    obtain ⟨s1, m, d⟩ := r
    simp only at *
    have now : Inside (box m) x ∨ ∃ q ∈ stack, Inside (box q) x := by
      obtain ⟨q, hq, ix⟩ := hx
      rcases List.mem_cons.mp hq with rfl | hq
      · exact .inl (keeps ix wx)
      · exact .inr ⟨q, hq, ix⟩
    cases d with
    | closed =>
      refine nothing_lost f g fuel s1 stack e s' rest h ne x wx ?_
      obtain ⟨q, hq, ix⟩ := hx
      rcases List.mem_cons.mp hq with rfl | hq
      · exact absurd wx (closed rfl x ix)
      · exact ⟨q, hq, ix⟩
    | stop why =>
      simp only [Option.some.injEq, Prod.mk.injEq] at h
      obtain ⟨_, _, rfl⟩ := h
      rcases now with ix | ⟨q, hq, ix⟩
      · exact ⟨m, by simp, ix⟩
      · exact ⟨q, by simp [hq], ix⟩
    | split c a up =>
      simp only at h
      cases hg : rules.range s1 m c with
      | none => simp [hg] at h; exact absurd h.1.symm ne
      | some v =>
        simp only [hg] at h
        split at h
        · simp at h; exact absurd h.1.symm ne
        · cases hs : rules.split s1 m c a with
          | none => simp [hs] at h; exact absurd h.1.symm ne
          | some v =>
            obtain ⟨y, z⟩ := v
            simp only [hs] at h
            have ⟨by', bz⟩ := splits c a y z hs
            have both : ∃ q ∈ y :: z :: stack, Inside (box q) x := by
              rcases now with ix | ⟨q, hq, ix⟩
              · rcases cut_covers a c _ x ix with i | i
                · exact ⟨y, by simp, by rw [by']; exact i⟩
                · exact ⟨z, by simp, by rw [bz]; exact i⟩
              · exact ⟨q, by simp [hq], ix⟩
            cases up with
            | true =>
              refine nothing_lost f g fuel s1 (z :: y :: stack) e s' rest (by simpa using h) ne x wx ?_
              obtain ⟨q, hq, ix⟩ := both
              exact ⟨q, by simp only [List.mem_cons] at hq ⊢; grind, ix⟩
            | false => exact nothing_lost f g fuel s1 (y :: z :: stack) e s' rest (by simpa using h) ne x wx both

theorem closed_empty (rules : Rules S N W) : ∀ (fuel : Nat) (s : S) (stack : List N) (s' : S) (rest : List N),
    run rules fuel s stack = some (.closed, s', rest) → rest = []
  | 0, _, _, _, _, h => by simp [run] at h
  | fuel + 1, s, [], _, _, h => by simp [run] at h; exact h.2
  | fuel + 1, s, n :: stack, s', rest, h => by
    simp only [run] at h
    generalize rules.explore s n = r at *
    obtain ⟨s1, m, d⟩ := r
    cases d with
    | closed => exact closed_empty rules fuel s1 stack s' rest h
    | stop why => simp at h
    | split c a up =>
      simp only at h
      cases hg : rules.range s1 m c with
      | none => simp [hg] at h
      | some v =>
        simp only [hg] at h
        split at h
        · simp at h
        · cases hs : rules.split s1 m c a with
          | none => simp [hs] at h
          | some v =>
            simp only [hs] at h
            cases up <;> exact closed_empty rules fuel s1 _ s' rest h

/-- **A closed tree is a proof.** If the search ends with every node closed, the root holds no wanted point, for example none
that costs less than the best plan. -/
theorem closed_none {rules : Rules S N W} {box : N → Box} {Wanted : List Int → Prop} (f : Faithful rules box) (g : Honest rules box Wanted)
    {fuel : Nat} {s s' : S} {root : N} {rest : List N} (h : run rules fuel s [root] = some (.closed, s', rest)) :
    ∀ x, Inside (box root) x → ¬Wanted x := by
  intro x ix wx
  obtain ⟨n, hn, _⟩ := nothing_lost f g fuel s [root] _ s' rest h (by simp) x wx ⟨root, by simp, ix⟩
  rw [closed_empty rules fuel s [root] s' rest h] at hn
  cases hn

/-! Advice from a heuristic or a trained model. -/

/-- The same rules, but `advice` says where to split. Advice that divides nothing is ignored. -/
def steer (rules : Rules S N W) (advice : S → N → Nat × Int × Bool) : Rules S N W where
  explore s n :=
    match rules.explore s n with
    | (s, n, .split c a up) =>
      match rules.range s n (advice s n).1 with
      | some (l, h) => if l ≤ (advice s n).2.1 ∧ (advice s n).2.1 < h then (s, n, .split (advice s n).1 (advice s n).2.1 (advice s n).2.2) else (s, n, .split c a up)
      | none => (s, n, .split c a up)
    | r => r
  range := rules.range
  split := rules.split

theorem steer_same (rules : Rules S N W) (advice : S → N → Nat × Int × Bool) (s : S) (n : N) :
    ((steer rules advice).explore s n).1 = (rules.explore s n).1 ∧ ((steer rules advice).explore s n).2.1 = (rules.explore s n).2.1 ∧
      (((steer rules advice).explore s n).2.2 = .closed ↔ (rules.explore s n).2.2 = .closed) := by
  simp only [steer]
  generalize rules.explore s n = r
  obtain ⟨s1, m, d⟩ := r
  cases d with
  | closed => simp
  | stop why => simp
  | split c a up =>
    simp only
    split
    · split <;> simp
    · simp

/-- **Any advice keeps the bound on the number of nodes**, by `nodes` and `root_nodes`. -/
theorem steered_faithful {rules : Rules S N W} {box : N → Box} (f : Faithful rules box) (advice : S → N → Nat × Int × Bool) :
    Faithful (steer rules advice) box :=
  ⟨fun s n p => by rw [(steer_same rules advice s n).2.1]; exact f.narrows s n p, f.range, f.split⟩

/-- **Any advice keeps a closed tree a proof**, by `closed_none`. -/
theorem steered_honest {rules : Rules S N W} {box : N → Box} {Wanted : List Int → Prop} (g : Honest rules box Wanted)
    (advice : S → N → Nat × Int × Bool) : Honest (steer rules advice) box Wanted :=
  ⟨fun s n h => g.closed s n ((steer_same rules advice s n).2.2.mp h), fun s n x ix wx => by
    rw [(steer_same rules advice s n).2.1]; exact g.keeps s n x ix wx⟩

end OptimizeProofs.TreeDriver
