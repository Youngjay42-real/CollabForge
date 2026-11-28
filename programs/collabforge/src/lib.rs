use anchor_lang::prelude::*;
use anchor_lang::system_program;
use anchor_spl::associated_token::AssociatedToken;
use anchor_spl::token::{self, Mint, MintTo, Token, TokenAccount};

declare_id!("9BsR6zvVVSEcvKYgPbSwpLUJGwE6Howw6QxivN1MKYPu");

pub const MAX_GOAL: u64 = u64::MAX / 2;
pub const MAX_FUNDING_WINDOW: i64 = 365 * 24 * 60 * 60;

#[program]
pub mod collabforge {
    use super::*;

    pub fn initialize_project(
        ctx: Context<InitializeProject>,
        name: String,
        funding_goal: u64,
        milestone_count: u8,
        funding_deadline: i64,
    ) -> Result<()> {
        require!(valid_name(&name), ForgeError::InvalidName);
        require!(
            funding_goal > 0 && funding_goal <= MAX_GOAL,
            ForgeError::InvalidGoal
        );
        require!(
            milestone_count > 0 && funding_goal >= u64::from(milestone_count),
            ForgeError::InvalidMilestones
        );
        let clock = Clock::get()?;
        require!(
            funding_deadline > clock.unix_timestamp
                && funding_deadline
                    <= clock
                        .unix_timestamp
                        .checked_add(MAX_FUNDING_WINDOW)
                        .ok_or(ForgeError::Overflow)?,
            ForgeError::InvalidDeadline
        );
        let p = &mut ctx.accounts.project;
        p.creator = ctx.accounts.creator.key();
        p.name = name;
        p.funding_goal = funding_goal;
        p.total_funded = 0;
        p.total_released = 0;
        p.milestone_count = milestone_count;
        p.completed_milestones = 0;
        p.funding_deadline = funding_deadline;
        p.cancelled = false;
        p.equity_mint = ctx.accounts.equity_mint.key();
        p.verifiers = vec![];
        p.bump = ctx.bumps.project;
        p.mint_bump = ctx.bumps.equity_mint;
        emit!(ProjectInitialized {
            project: p.key(),
            creator: p.creator,
            name: p.name.clone(),
            funding_goal,
            milestone_count,
            funding_deadline,
            equity_mint: p.equity_mint,
            timestamp: clock.unix_timestamp,
            slot: clock.slot
        });
        Ok(())
    }

    pub fn contribute(ctx: Context<Contribute>, amount: u64) -> Result<()> {
        let p = &mut ctx.accounts.project;
        let clock = Clock::get()?;
        require!(!p.cancelled, ForgeError::ProjectCancelled);
        require!(
            clock.unix_timestamp < p.funding_deadline,
            ForgeError::DeadlineExpired
        );
        let c = &mut ctx.accounts.contribution;
        let (new_total, awarded, early) = contribution_terms(
            p.total_funded,
            p.funding_goal,
            p.completed_milestones,
            amount,
        )?;
        if c.project == Pubkey::default() {
            require!(
                c.amount == 0
                    && c.equity_earned == 0
                    && c.equity_claimed == 0
                    && c.early_amount == 0
                    && c.contributor == Pubkey::default(),
                ForgeError::InvalidContribution
            );
            c.project = p.key();
            c.contributor = ctx.accounts.contributor.key();
            c.bump = ctx.bumps.contribution;
        }
        require_keys_eq!(c.project, p.key(), ForgeError::InvalidContribution);
        require_keys_eq!(
            c.contributor,
            ctx.accounts.contributor.key(),
            ForgeError::InvalidContribution
        );
        require_eq!(
            c.bump,
            ctx.bumps.contribution,
            ForgeError::InvalidContribution
        );
        c.amount = checked_add(c.amount, amount)?;
        c.equity_earned = checked_add(c.equity_earned, awarded)?;
        if early {
            c.early_amount = checked_add(c.early_amount, amount)?;
        }
        system_program::transfer(
            CpiContext::new(
                ctx.accounts.system_program.to_account_info(),
                system_program::Transfer {
                    from: ctx.accounts.contributor.to_account_info(),
                    to: p.to_account_info(),
                },
            ),
            amount,
        )?;
        p.total_funded = new_total;
        emit!(ContributionAdded {
            project: p.key(),
            contributor: c.contributor,
            contribution: c.key(),
            amount,
            is_early: early,
            equity_awarded: awarded,
            contributor_amount: c.amount,
            contributor_equity_earned: c.equity_earned,
            total_funded: new_total,
            timestamp: clock.unix_timestamp,
            slot: clock.slot
        });
        Ok(())
    }

    pub fn complete_milestone(ctx: Context<CompleteMilestone>, index: u8) -> Result<()> {
        let p = &mut ctx.accounts.project;
        require!(!p.cancelled, ForgeError::ProjectCancelled);
        let signer = ctx.accounts.authority.key();
        require!(
            signer == p.creator || p.verifiers.contains(&signer),
            ForgeError::Unauthorized
        );
        let amount = milestone_payment(
            p.funding_goal,
            p.total_funded,
            p.total_released,
            p.milestone_count,
            p.completed_milestones,
            index,
        )?;
        let escrow = p.to_account_info();
        let recipient = ctx.accounts.creator.to_account_info();
        let rent = Rent::get()?.minimum_balance(escrow.data_len());
        let remaining = escrow
            .lamports()
            .checked_sub(amount)
            .ok_or(ForgeError::InsufficientEscrow)?;
        require!(remaining >= rent, ForgeError::InsufficientEscrow);
        let received = checked_add(recipient.lamports(), amount)?;
        **escrow.try_borrow_mut_lamports()? = remaining;
        **recipient.try_borrow_mut_lamports()? = received;
        p.total_released = checked_add(p.total_released, amount)?;
        p.completed_milestones = p
            .completed_milestones
            .checked_add(1)
            .ok_or(ForgeError::Overflow)?;
        let clock = Clock::get()?;
        emit!(MilestoneCompleted {
            project: p.key(),
            authority: signer,
            creator: p.creator,
            milestone_index: index,
            completed_milestones: p.completed_milestones,
            amount_released: amount,
            total_released: p.total_released,
            timestamp: clock.unix_timestamp,
            slot: clock.slot
        });
        Ok(())
    }

    pub fn claim_equity(ctx: Context<ClaimEquity>) -> Result<()> {
        let p = &ctx.accounts.project;
        require!(!p.cancelled, ForgeError::ProjectCancelled);
        require_eq!(
            p.total_funded,
            p.funding_goal,
            ForgeError::FundingIncomplete
        );
        let c = &mut ctx.accounts.contribution;
        let amount = claimable(c.equity_earned, c.equity_claimed)?;
        let bump = [p.bump];
        let seeds: &[&[u8]] = &[b"project", p.creator.as_ref(), p.name.as_bytes(), &bump];
        token::mint_to(
            CpiContext::new_with_signer(
                ctx.accounts.token_program.to_account_info(),
                MintTo {
                    mint: ctx.accounts.equity_mint.to_account_info(),
                    to: ctx.accounts.contributor_equity_account.to_account_info(),
                    authority: p.to_account_info(),
                },
                &[seeds],
            ),
            amount,
        )?;
        c.equity_claimed = c.equity_earned;
        let clock = Clock::get()?;
        emit!(EquityClaimed {
            project: p.key(),
            contributor: c.contributor,
            contribution: c.key(),
            equity_mint: p.equity_mint,
            token_account: ctx.accounts.contributor_equity_account.key(),
            amount,
            total_claimed: c.equity_claimed,
            timestamp: clock.unix_timestamp,
            slot: clock.slot
        });
        Ok(())
    }

    pub fn set_verifiers(ctx: Context<SetVerifiers>, verifiers: Vec<Pubkey>) -> Result<()> {
        require!(
            !ctx.accounts.project.cancelled,
            ForgeError::ProjectCancelled
        );
        require!(verifiers.len() <= 5, ForgeError::TooManyVerifiers);
        for (i, key) in verifiers.iter().enumerate() {
            require!(
                *key != Pubkey::default() && !verifiers[..i].contains(key),
                ForgeError::InvalidVerifier
            );
        }
        ctx.accounts.project.verifiers = verifiers;
        Ok(())
    }

    pub fn cancel_project(ctx: Context<CancelProject>) -> Result<()> {
        let p = &mut ctx.accounts.project;
        require!(!p.cancelled, ForgeError::ProjectCancelled);
        require!(
            p.completed_milestones == 0 && p.total_funded < p.funding_goal,
            ForgeError::CannotCancel
        );
        p.cancelled = true;
        let clock = Clock::get()?;
        emit!(ProjectCancelled {
            project: p.key(),
            authority: ctx.accounts.creator.key(),
            timestamp: clock.unix_timestamp,
            slot: clock.slot,
        });
        Ok(())
    }

    pub fn expire_project(ctx: Context<ExpireProject>) -> Result<()> {
        let p = &mut ctx.accounts.project;
        require!(!p.cancelled, ForgeError::ProjectCancelled);
        require!(
            p.completed_milestones == 0 && p.total_funded < p.funding_goal,
            ForgeError::CannotCancel
        );
        let clock = Clock::get()?;
        require!(
            clock.unix_timestamp >= p.funding_deadline,
            ForgeError::DeadlineActive
        );
        p.cancelled = true;
        emit!(ProjectExpired {
            project: p.key(),
            authority: ctx.accounts.authority.key(),
            timestamp: clock.unix_timestamp,
            slot: clock.slot,
        });
        Ok(())
    }

    pub fn refund_contribution(ctx: Context<RefundContribution>) -> Result<()> {
        let p = &mut ctx.accounts.project;
        let c = &mut ctx.accounts.contribution;
        require!(p.cancelled, ForgeError::RefundUnavailable);
        require!(
            c.amount > 0 && c.equity_claimed == 0,
            ForgeError::RefundUnavailable
        );
        let amount = c.amount;
        let escrow = p.to_account_info();
        let contributor = ctx.accounts.contributor.to_account_info();
        let rent = Rent::get()?.minimum_balance(escrow.data_len());
        let remaining = escrow
            .lamports()
            .checked_sub(amount)
            .ok_or(ForgeError::InsufficientEscrow)?;
        require!(remaining >= rent, ForgeError::InsufficientEscrow);
        **escrow.try_borrow_mut_lamports()? = remaining;
        **contributor.try_borrow_mut_lamports()? = checked_add(contributor.lamports(), amount)?;
        p.total_funded = p
            .total_funded
            .checked_sub(amount)
            .ok_or(ForgeError::InvalidContribution)?;
        c.amount = 0;
        c.early_amount = 0;
        c.equity_earned = 0;
        let clock = Clock::get()?;
        emit!(ContributionRefunded {
            project: p.key(),
            contributor: c.contributor,
            contribution: c.key(),
            amount,
            total_funded: p.total_funded,
            timestamp: clock.unix_timestamp,
            slot: clock.slot,
        });
        Ok(())
    }
}

#[derive(Accounts)]
#[instruction(name: String)]
pub struct InitializeProject<'info> {
    #[account(mut, constraint = valid_name(&name) @ ForgeError::InvalidName)]
    pub creator: Signer<'info>,
    #[account(init, payer = creator, space = Project::SPACE, seeds = [b"project", creator.key().as_ref(), name.as_bytes()], bump)]
    pub project: Account<'info, Project>,
    #[account(init, payer = creator, seeds = [b"equity_mint", project.key().as_ref()], bump, mint::decimals = 9, mint::authority = project, mint::freeze_authority = project)]
    pub equity_mint: Account<'info, Mint>,
    pub token_program: Program<'info, Token>,
    pub system_program: Program<'info, System>,
    pub rent: Sysvar<'info, Rent>,
}

#[derive(Accounts)]
pub struct Contribute<'info> {
    #[account(mut)]
    pub contributor: Signer<'info>,
    #[account(mut, seeds = [b"project", project.creator.as_ref(), project.name.as_bytes()], bump = project.bump)]
    pub project: Account<'info, Project>,
    #[account(init_if_needed, payer = contributor, space = Contribution::SPACE, seeds = [b"contribution", project.key().as_ref(), contributor.key().as_ref()], bump)]
    pub contribution: Account<'info, Contribution>,
    pub system_program: Program<'info, System>,
}

#[derive(Accounts)]
pub struct CompleteMilestone<'info> {
    pub authority: Signer<'info>,
    #[account(mut, seeds = [b"project", project.creator.as_ref(), project.name.as_bytes()], bump = project.bump)]
    pub project: Account<'info, Project>,
    /// CHECK: Fixed stored creator address; only receives lamports.
    #[account(mut, address = project.creator @ ForgeError::Unauthorized)]
    pub creator: UncheckedAccount<'info>,
}

#[derive(Accounts)]
pub struct ClaimEquity<'info> {
    #[account(mut)]
    pub contributor: Signer<'info>,
    #[account(seeds = [b"project", project.creator.as_ref(), project.name.as_bytes()], bump = project.bump, has_one = equity_mint)]
    pub project: Account<'info, Project>,
    #[account(mut, seeds = [b"contribution", project.key().as_ref(), contributor.key().as_ref()], bump = contribution.bump, has_one = project, has_one = contributor)]
    pub contribution: Account<'info, Contribution>,
    #[account(mut, seeds = [b"equity_mint", project.key().as_ref()], bump = project.mint_bump, mint::authority = project, mint::freeze_authority = project, mint::decimals = 9)]
    pub equity_mint: Account<'info, Mint>,
    #[account(init_if_needed, payer = contributor, associated_token::mint = equity_mint, associated_token::authority = contributor)]
    pub contributor_equity_account: Account<'info, TokenAccount>,
    pub token_program: Program<'info, Token>,
    pub associated_token_program: Program<'info, AssociatedToken>,
    pub system_program: Program<'info, System>,
}

#[derive(Accounts)]
pub struct SetVerifiers<'info> {
    pub creator: Signer<'info>,
    #[account(mut, seeds = [b"project", project.creator.as_ref(), project.name.as_bytes()], bump = project.bump, has_one = creator @ ForgeError::Unauthorized)]
    pub project: Account<'info, Project>,
}

#[derive(Accounts)]
pub struct CancelProject<'info> {
    pub creator: Signer<'info>,
    #[account(mut, seeds = [b"project", project.creator.as_ref(), project.name.as_bytes()], bump = project.bump, has_one = creator @ ForgeError::Unauthorized)]
    pub project: Account<'info, Project>,
}

#[derive(Accounts)]
pub struct ExpireProject<'info> {
    pub authority: Signer<'info>,
    #[account(mut, seeds = [b"project", project.creator.as_ref(), project.name.as_bytes()], bump = project.bump)]
    pub project: Account<'info, Project>,
}

#[derive(Accounts)]
pub struct RefundContribution<'info> {
    #[account(mut)]
    pub contributor: Signer<'info>,
    #[account(mut, seeds = [b"project", project.creator.as_ref(), project.name.as_bytes()], bump = project.bump)]
    pub project: Account<'info, Project>,
    #[account(mut, seeds = [b"contribution", project.key().as_ref(), contributor.key().as_ref()], bump = contribution.bump, has_one = project, has_one = contributor)]
    pub contribution: Account<'info, Contribution>,
}

#[account]
pub struct Project {
    pub creator: Pubkey,
    pub name: String,
    pub funding_goal: u64,
    pub total_funded: u64,
    pub total_released: u64,
    pub milestone_count: u8,
    pub completed_milestones: u8,
    pub funding_deadline: i64,
    pub cancelled: bool,
    pub equity_mint: Pubkey,
    pub verifiers: Vec<Pubkey>,
    pub bump: u8,
    pub mint_bump: u8,
}
impl Project {
    pub const SPACE: usize = 309;
}

#[account]
pub struct Contribution {
    pub project: Pubkey,
    pub contributor: Pubkey,
    pub amount: u64,
    pub early_amount: u64,
    pub equity_earned: u64,
    pub equity_claimed: u64,
    pub bump: u8,
}
impl Contribution {
    pub const SPACE: usize = 105;
}

fn valid_name(name: &str) -> bool {
    !name.trim().is_empty() && name.len() <= 32
}
fn checked_add(a: u64, b: u64) -> Result<u64> {
    a.checked_add(b).ok_or_else(|| error!(ForgeError::Overflow))
}
fn claimable(earned: u64, claimed: u64) -> Result<u64> {
    let amount = earned
        .checked_sub(claimed)
        .ok_or(ForgeError::InvalidContribution)?;
    require!(amount > 0, ForgeError::NothingToClaim);
    Ok(amount)
}
fn contribution_terms(
    funded: u64,
    goal: u64,
    completed: u8,
    amount: u64,
) -> Result<(u64, u64, bool)> {
    require!(amount > 0, ForgeError::ZeroContribution);
    require!(completed == 0 && funded < goal, ForgeError::FundingClosed);
    let total = checked_add(funded, amount)?;
    require!(total <= goal, ForgeError::GoalExceeded);
    let early = u128::from(funded) * 2 < u128::from(goal);
    let equity = u128::from(amount) * if early { 150 } else { 100 } / 100;
    Ok((
        total,
        u64::try_from(equity).map_err(|_| error!(ForgeError::Overflow))?,
        early,
    ))
}
fn milestone_payment(
    goal: u64,
    funded: u64,
    released: u64,
    count: u8,
    completed: u8,
    index: u8,
) -> Result<u64> {
    require!(funded == goal, ForgeError::FundingIncomplete);
    require!(
        count > 0 && completed < count,
        ForgeError::InvalidMilestones
    );
    require_eq!(index, completed, ForgeError::OutOfOrder);
    let base = goal / u64::from(count);
    require!(
        released == base * u64::from(completed),
        ForgeError::InvalidContribution
    );
    Ok(if completed == count - 1 {
        goal - released
    } else {
        base
    })
}

#[event]
pub struct ProjectInitialized {
    pub project: Pubkey,
    pub creator: Pubkey,
    pub name: String,
    pub funding_goal: u64,
    pub milestone_count: u8,
    pub funding_deadline: i64,
    pub equity_mint: Pubkey,
    pub timestamp: i64,
    pub slot: u64,
}
#[event]
pub struct ProjectCancelled {
    pub project: Pubkey,
    pub authority: Pubkey,
    pub timestamp: i64,
    pub slot: u64,
}
#[event]
pub struct ProjectExpired {
    pub project: Pubkey,
    pub authority: Pubkey,
    pub timestamp: i64,
    pub slot: u64,
}
#[event]
pub struct ContributionRefunded {
    pub project: Pubkey,
    pub contributor: Pubkey,
    pub contribution: Pubkey,
    pub amount: u64,
    pub total_funded: u64,
    pub timestamp: i64,
    pub slot: u64,
}
#[event]
pub struct ContributionAdded {
    pub project: Pubkey,
    pub contributor: Pubkey,
    pub contribution: Pubkey,
    pub amount: u64,
    pub is_early: bool,
    pub equity_awarded: u64,
    pub contributor_amount: u64,
    pub contributor_equity_earned: u64,
    pub total_funded: u64,
    pub timestamp: i64,
    pub slot: u64,
}
#[event]
pub struct MilestoneCompleted {
    pub project: Pubkey,
    pub authority: Pubkey,
    pub creator: Pubkey,
    pub milestone_index: u8,
    pub completed_milestones: u8,
    pub amount_released: u64,
    pub total_released: u64,
    pub timestamp: i64,
    pub slot: u64,
}
#[event]
pub struct EquityClaimed {
    pub project: Pubkey,
    pub contributor: Pubkey,
    pub contribution: Pubkey,
    pub equity_mint: Pubkey,
    pub token_account: Pubkey,
    pub amount: u64,
    pub total_claimed: u64,
    pub timestamp: i64,
    pub slot: u64,
}

#[error_code]
pub enum ForgeError {
    #[msg("Name must be nonempty and at most 32 UTF-8 bytes")]
    InvalidName,
    #[msg("Funding goal must be between 1 and u64::MAX / 2 lamports")]
    InvalidGoal,
    #[msg("Invalid milestone count or no milestones remain")]
    InvalidMilestones,
    #[msg("Contribution must be positive")]
    ZeroContribution,
    #[msg("Project funding is closed")]
    FundingClosed,
    #[msg("Contribution exceeds remaining goal")]
    GoalExceeded,
    #[msg("Arithmetic overflow")]
    Overflow,
    #[msg("Contribution accounting is invalid")]
    InvalidContribution,
    #[msg("Only the creator or an authorized verifier may perform this action")]
    Unauthorized,
    #[msg("Project must be fully funded before release")]
    FundingIncomplete,
    #[msg("Milestones must be completed in sequence")]
    OutOfOrder,
    #[msg("Escrow must preserve rent exemption")]
    InsufficientEscrow,
    #[msg("No unclaimed equity remains")]
    NothingToClaim,
    #[msg("At most five verifiers are allowed")]
    TooManyVerifiers,
    #[msg("Verifiers must be unique and nonzero")]
    InvalidVerifier,
    #[msg("Funding deadline must be in the future and within one year")]
    InvalidDeadline,
    #[msg("Funding deadline has passed")]
    DeadlineExpired,
    #[msg("Funding deadline has not passed")]
    DeadlineActive,
    #[msg("Project is cancelled")]
    ProjectCancelled,
    #[msg("Only an underfunded project with no completed milestones can be cancelled")]
    CannotCancel,
    #[msg("No refundable contribution is available")]
    RefundUnavailable,
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn early_boundary_and_crossing() {
        assert_eq!(contribution_terms(0, 100, 0, 60).unwrap(), (60, 90, true));
        assert_eq!(contribution_terms(49, 100, 0, 2).unwrap(), (51, 3, true));
        assert_eq!(contribution_terms(50, 100, 0, 2).unwrap(), (52, 2, false));
        assert_eq!(contribution_terms(50, 101, 0, 2).unwrap(), (52, 3, true));
        assert_eq!(contribution_terms(0, 100, 0, 1).unwrap(), (1, 1, true));
    }
    #[test]
    fn funding_guards_and_overflow() {
        assert!(contribution_terms(0, 100, 0, 0).is_err());
        assert!(contribution_terms(99, 100, 0, 2).is_err());
        assert!(contribution_terms(100, 100, 0, 1).is_err());
        assert!(contribution_terms(0, 100, 1, 1).is_err());
        assert!(contribution_terms(u64::MAX - 1, u64::MAX, 0, 2).is_err());
        assert_eq!(
            contribution_terms(0, MAX_GOAL, 0, MAX_GOAL).unwrap().1,
            (u128::from(MAX_GOAL) * 150 / 100) as u64
        );
    }
    #[test]
    fn sequential_release_and_rounding() {
        assert_eq!(milestone_payment(10, 10, 0, 3, 0, 0).unwrap(), 3);
        assert_eq!(milestone_payment(10, 10, 3, 3, 1, 1).unwrap(), 3);
        assert_eq!(milestone_payment(10, 10, 6, 3, 2, 2).unwrap(), 4);
        assert!(milestone_payment(10, 9, 0, 3, 0, 0).is_err());
        assert!(milestone_payment(10, 10, 0, 3, 0, 1).is_err());
        assert!(milestone_payment(10, 10, 10, 3, 3, 3).is_err());
    }
    #[test]
    fn incremental_claims_and_utf8_names() {
        assert_eq!(claimable(90, 60).unwrap(), 30);
        assert!(claimable(90, 90).is_err());
        assert!(claimable(90, 91).is_err());
        assert!(valid_name(&"é".repeat(16)));
        assert!(!valid_name(&"é".repeat(17)));
        assert!(!valid_name("  "));
    }
    #[test]
    fn serialized_layouts() {
        let p = Project {
            creator: Pubkey::new_unique(),
            name: "a".repeat(32),
            funding_goal: 10,
            total_funded: 0,
            total_released: 0,
            milestone_count: 1,
            completed_milestones: 0,
            funding_deadline: 1_900_000_000,
            cancelled: false,
            equity_mint: Pubkey::new_unique(),
            verifiers: vec![Pubkey::new_unique(); 5],
            bump: 255,
            mint_bump: 254,
        };
        let mut bytes = vec![];
        p.try_serialize(&mut bytes).unwrap();
        assert_eq!(bytes.len(), Project::SPACE);
        let c = Contribution {
            project: p.creator,
            contributor: p.creator,
            amount: 0,
            early_amount: 0,
            equity_earned: 0,
            equity_claimed: 0,
            bump: 255,
        };
        let mut bytes = vec![];
        c.try_serialize(&mut bytes).unwrap();
        assert_eq!(bytes.len(), Contribution::SPACE);
    }
}
