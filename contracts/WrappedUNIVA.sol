// SPDX-License-Identifier: MIT
pragma solidity ^0.8.20;

/**
 * @title Wrapped UNIVA (wUNIVA) — ERC-20 / BEP-20 Bridge Token
 * @notice 1:1 L1-backed Wrapped UNIVA for Base, Ethereum, Arbitrum (Uniswap) & BSC (PancakeSwap).
 *         Hard cap strictly matches UNIVA Sovereign L1 Genesis Supply: 5,000,000 wUNIVA.
 */
contract WrappedUNIVA {
    string public constant name = "Wrapped UNIVA";
    string public constant symbol = "wUNIVA";
    uint8 public constant decimals = 18;
    uint256 public constant MAX_SUPPLY = 5_000_000 * 1e18;

    uint256 public totalSupply;
    address public owner;
    address public pendingOwner;
    mapping(address => bool) public isBridgeMinter;

    mapping(address => uint256) public balanceOf;
    mapping(address => mapping(address => uint256)) public allowance;

    event Transfer(address indexed from, address indexed to, uint256 value);
    event Approval(address indexed owner, address indexed spender, uint256 value);
    event OwnershipTransferStarted(address indexed previousOwner, address indexed newOwner);
    event OwnershipTransferred(address indexed previousOwner, address indexed newOwner);
    event BridgeMinterUpdated(address indexed minter, bool allowed);
    event BridgeBurnToL1(address indexed from, uint256 amount, string univaL1Address);

    error Unauthorized();
    error ZeroAddress();
    error ExceedsMaxSupply();
    error InsufficientBalance();
    error InsufficientAllowance();

    modifier onlyOwner() {
        if (msg.sender != owner) revert Unauthorized();
        _;
    }

    modifier onlyMinter() {
        if (msg.sender != owner && !isBridgeMinter[msg.sender]) revert Unauthorized();
        _;
    }

    constructor(address initialOwner) {
        if (initialOwner == address(0)) revert ZeroAddress();
        owner = initialOwner;
        isBridgeMinter[initialOwner] = true;
        emit OwnershipTransferred(address(0), initialOwner);
        emit BridgeMinterUpdated(initialOwner, true);
    }

    function transferOwnership(address newOwner) external onlyOwner {
        if (newOwner == address(0)) revert ZeroAddress();
        pendingOwner = newOwner;
        emit OwnershipTransferStarted(owner, newOwner);
    }

    function acceptOwnership() external {
        if (msg.sender != pendingOwner) revert Unauthorized();
        address prev = owner;
        owner = pendingOwner;
        pendingOwner = address(0);
        emit OwnershipTransferred(prev, owner);
    }

    function setBridgeMinter(address minter, bool allowed) external onlyOwner {
        if (minter == address(0)) revert ZeroAddress();
        isBridgeMinter[minter] = allowed;
        emit BridgeMinterUpdated(minter, allowed);
    }

    /// @notice Mint wUNIVA backed 1:1 by locked UNIVA in the L1 Liquidity/Bridge vault.
    function mintByBridge(address to, uint256 amount) external onlyMinter {
        if (to == address(0)) revert ZeroAddress();
        if (totalSupply + amount > MAX_SUPPLY) revert ExceedsMaxSupply();
        totalSupply += amount;
        unchecked {
            balanceOf[to] += amount;
        }
        emit Transfer(address(0), to, amount);
    }

    /// @notice Burn wUNIVA to unlock native UNIVA back on UNIVA Sovereign L1.
    function burnForL1(uint256 amount, string calldata univaL1Address) external {
        if (balanceOf[msg.sender] < amount) revert InsufficientBalance();
        unchecked {
            balanceOf[msg.sender] -= amount;
        }
        totalSupply -= amount;
        emit Transfer(msg.sender, address(0), amount);
        emit BridgeBurnToL1(msg.sender, amount, univaL1Address);
    }

    function transfer(address to, uint256 amount) external returns (bool) {
        return _transfer(msg.sender, to, amount);
    }

    function approve(address spender, uint256 amount) external returns (bool) {
        if (spender == address(0)) revert ZeroAddress();
        allowance[msg.sender][spender] = amount;
        emit Approval(msg.sender, spender, amount);
        return true;
    }

    function transferFrom(address from, address to, uint256 amount) external returns (bool) {
        uint256 allowed = allowance[from][msg.sender];
        if (allowed != type(uint256).max) {
            if (allowed < amount) revert InsufficientAllowance();
            unchecked {
                allowance[from][msg.sender] = allowed - amount;
            }
        }
        return _transfer(from, to, amount);
    }

    function _transfer(address from, address to, uint256 amount) internal returns (bool) {
        if (to == address(0)) revert ZeroAddress();
        if (balanceOf[from] < amount) revert InsufficientBalance();
        unchecked {
            balanceOf[from] -= amount;
            balanceOf[to] += amount;
        }
        emit Transfer(from, to, amount);
        return true;
    }
}
