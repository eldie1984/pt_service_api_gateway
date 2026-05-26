-- Add username field to users table
ALTER TABLE portfolio_service.users 
ADD COLUMN IF NOT EXISTS username VARCHAR(50) UNIQUE NOT NULL DEFAULT '';

-- Create index for username lookup
CREATE INDEX IF NOT EXISTS idx_users_username ON portfolio_service.users(username);

-- Update existing demo user with a username
UPDATE portfolio_service.users 
SET username = 'demo' 
WHERE email = 'demo@example.com' AND username = '';

-- Make username column NOT NULL after setting defaults
ALTER TABLE portfolio_service.users 
ALTER COLUMN username SET NOT NULL;
